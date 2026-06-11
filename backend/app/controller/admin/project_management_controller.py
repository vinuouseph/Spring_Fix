from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.dtos.request_dtos import GitRepoDTO
from app.dtos.response_dtos import ResponseDTO
from app.main import get_db
from app.repository.git_repo_repository import GitRepoRepository
from app.services.admin.git_repo_services import archival_and_download_file
from app.services.admin.spring_fix_services import SpringFix

router = APIRouter(prefix="/git",tags=["git"])

def get_spring_fix_service(db : Session = Depends(get_db)) -> SpringFix:
    repo = GitRepoRepository(db=db)
    return SpringFix(repo=repo)

@router.post("/add-project", response_model=ResponseDTO, response_model_exclude_none=True)
async def add_git_projects(repo_details:GitRepoDTO,spring_fix : SpringFix = Depends(get_spring_fix_service)):
    return await spring_fix.add_new_repo(repo_dto=repo_details)

@router.get("/get-project", response_model=ResponseDTO)
async def get_git_project(project_id : int, spring_fix : SpringFix = Depends(get_spring_fix_service)):
    return await spring_fix.get_project_details(project_id=project_id)

@router.get("/get-all-projects", response_model=ResponseDTO)
async def get_all_projects(spring_fix : SpringFix = Depends(get_spring_fix_service)):
    return await spring_fix.get_all_projects()

@router.delete("/delete-project/{project_id}", response_model=ResponseDTO)
async def delete_project(project_id: int, spring_fix: SpringFix = Depends(get_spring_fix_service)):
    return await spring_fix.delete_project(project_id=project_id)

@router.get("/download-project/{folder_location:path}")
async def download_project(folder_location: str):
    return await archival_and_download_file(location=folder_location)