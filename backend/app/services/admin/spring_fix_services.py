import shutil
from datetime import datetime
import uuid
from app.core.config import settings
from app.db_configs.models import GitRepos
import logging
import os
from app.dtos.request_dtos import GitRepoDTO
from app.dtos.response_dtos import ResponseDTO, ProjectDetailsDTO
from app.exception.spring_fix_exceptions import SpringFixException
from app.process.git_utils import is_valid_git_repo, clone_project_from_git
from app.repository.git_repo_repository import GitRepoRepository
from app.schedulers.git_puller import cwd_list, update_cwd_list_run_pipeline
from app.workers.kafka_producers import produce_spring_fix_event
from app.workers.models import SpringFixKafka

logger = logging.getLogger(__name__)

class SpringFix:

    def __init__(self, repo:GitRepoRepository):
        self.repo = repo

    async def add_new_repo(self, repo_dto:GitRepoDTO):

        """
            Adds a new Git repository to the database.

            Args:
                repo_dto (GitRepoDTO): DTO containing repository details.

            Returns:
                ResponseDTO: Result of the operation.

            Raises:
                SpringFixException: If there is an internal server error.

            """

        git_repos = GitRepos(**repo_dto.model_dump())
        git_repos.status = 0
        try:
            if not await is_valid_git_repo(git_repos.git_repo_url):
                raise SpringFixException(f"Invalid Git Url : {git_repos.git_repo_url}")

            if await self.repo.is_git_repo_already_exist(git_repos.git_repo_url):
                raise SpringFixException(f"Project with git url {git_repos.git_repo_url} already exists", status_code=400)

            git_repo_directory = settings.git_repo_directory

            extracted_project_name = git_repos.git_repo_url.split("/")[-1].split(".")[0]
            project_dir = (
                f"{git_repo_directory}/"
                f"{datetime.now().strftime('%Y%m%d')}_"
                f"{extracted_project_name}_"
                f"{uuid.uuid4().hex}"
            )

            os.makedirs(project_dir, exist_ok=True)

            await clone_project_from_git(repo_url=git_repos.git_repo_url, cwd=project_dir)

            full_directory_location = project_dir+f"/{extracted_project_name}"
            temp_directory_location = project_dir+f"/{extracted_project_name}"+"_work_folder"

            shutil.copytree(full_directory_location, temp_directory_location)

            git_repos.git_directory_location = full_directory_location

            #await update_cwd_list_run_pipeline(full_directory_location=full_directory_location, temp_directory_location=temp_directory_location)

            spring_fix_kafka = SpringFixKafka(full_directory_location=full_directory_location, temp_directory_location=temp_directory_location)
            await produce_spring_fix_event(spring_fix_kafka=spring_fix_kafka)

            git_repos = await self.repo.create_git_repo(git_repo=git_repos)
            logger.info(f"Added the project with id {git_repos.id} to db")

            return ResponseDTO(message="Project added successfully", status_code=201)

        except SpringFixException:
            raise

        except Exception as e:
            logger.exception(f"Internal Server Error : {e}")
            raise SpringFixException(message="Internal server error, contact admin", status_code=500)


    async def get_project_details(self, project_id : int):
        """
            Gets Project details from the database

            Args:
                project_id (int)

            Returns:
                ResponseDTO: Result of the operation.

            Raises:
                SpringFixException: If there is an internal server error.

            """

        if project_id is None or project_id<=0:
            raise SpringFixException(message="Invalid Project ID", status_code=400)

        try:
            git_repo: GitRepos = await self.repo.find_by_id(project_id=project_id)

            if git_repo is not None:
                project_details: ProjectDetailsDTO = ProjectDetailsDTO(project_id=git_repo.id,
                                                                       project_name=git_repo.project_name,
                                                                       project_description=git_repo.project_description,
                                                                       project_type=git_repo.project_type,
                                                                       git_repo_url=git_repo.git_repo_url)

                logger.info(f"Projects fetched successfully for project id : {project_id}")
                return ResponseDTO(message="Projects fetched successfully...", status_code=200, project_details=project_details)
            else:
                logger.error(f"Projects not found for id : {project_id}")
                raise SpringFixException(message=f"Projects not found for id : {project_id}",status_code=404)

        except SpringFixException:
            raise

        except Exception as e:
            logger.exception(f"Internal Server Error : {e}")
            raise SpringFixException(message=f"Internal Server Error : {e}", status_code=500)


    async def get_all_projects(self):
        """
        Returns all projects stored in the database.

        Returns:
            ResponseDTO: A response containing the list of all projects.

        Raises:
            SpringFixException: If there is an internal server error.
        """
        try:
            git_repos: list = await self.repo.find_all()
            projects = [
                ProjectDetailsDTO(
                    project_id=repo.id,
                    project_name=repo.project_name,
                    project_description=repo.project_description,
                    project_type=repo.project_type,
                    git_repo_url=repo.git_repo_url,
                )
                for repo in git_repos
            ]
            logger.info(f"Fetched all {len(projects)} projects")
            return ResponseDTO(message="Projects fetched successfully", status_code=200, projects=projects)

        except Exception as e:
            logger.exception(f"Internal Server Error : {e}")
            raise SpringFixException(message="Internal server error, contact admin", status_code=500)

    async def delete_project(self, project_id: int):
        """
        Deletes a project by ID from the database and removes its files.
        """
        try:
            git_repo: GitRepos = await self.repo.find_by_id(project_id=project_id)
            if not git_repo:
                raise SpringFixException(message=f"Project not found for id : {project_id}", status_code=404)
            
            # Delete directory if it exists
            if git_repo.git_directory_location and os.path.exists(git_repo.git_directory_location):
                try:
                    parent_dir = os.path.dirname(git_repo.git_directory_location)
                    shutil.rmtree(parent_dir, ignore_errors=True)
                except Exception as e:
                    logger.warning(f"Failed to delete directory {git_repo.git_directory_location}: {e}")
            
            await self.repo.delete_by_id(project_id)
            logger.info(f"Project with id {project_id} deleted successfully")
            return ResponseDTO(message="Project deleted successfully", status_code=200)

        except SpringFixException:
            raise
        except Exception as e:
            logger.exception(f"Internal Server Error : {e}")
            raise SpringFixException(message="Internal server error, contact admin", status_code=500)