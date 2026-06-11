from sqlalchemy import Column, String, Integer

from app.db_configs.db_configuration import Base

class GitRepos(Base):
    __tablename__ = "git_repos"

    id = Column(Integer, primary_key=True, index=True)
    project_name = Column(String(20), nullable=False)
    project_description = Column(String(100), nullable=True)
    project_type = Column(String(50), nullable=False)
    git_repo_url = Column(String(200), nullable=False)
    git_directory_location = Column(String(200), nullable=False)
    status = Column(Integer, nullable=False)