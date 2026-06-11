import os.path
import logging
from sqlalchemy.orm import Session

from app.agents.project_fix_agent.pipeline import get_initial_state, run_the_pipeline
from app.db_configs.models import GitRepos
from app.process.git_utils import extract_project_name, pull_via_git
from app.services.admin.git_repo_services import get_url_location
from app.workers.models import SpringFixResult

logger = logging.getLogger(__name__)

cwd_list = set()

async def pull_from_git():
    new_cwd_list = cwd_list.copy()
    try:
        if new_cwd_list is not None:
            for wd in new_cwd_list:
                if os.path.exists(wd):
                    project_name = extract_project_name(wd)
                    logger.info(f"pulling from git for project {project_name}....")
                    if wd is not None:
                        pull_result = pull_via_git(wd=wd)

                        if 'already up to date' in pull_result.lower():
                            logger.info(f"{project_name} is already upto date")
                        else:
                            logger.info(f"""some changes are there for {project_name}
                                                changes are : {pull_result}
                                            """)
                            initial_state : dict = get_initial_state(project_path=wd)
                            final_state = initial_state.copy()
                            async for stream_chunk in run_the_pipeline(initial_state=initial_state,
                                                                       final_state=final_state):
                                pass

                            print(final_state)

                else:
                    logger.info(f"Directory {wd} not found...")
                    cwd_list.remove(wd)

    except Exception as e:
        logger.error(e)

def fetch_git_project_on_startup(db : Session):
    try:
        list_of_git_repos: list[GitRepos] = db.query(GitRepos).all()
        for git_repo in list_of_git_repos:
            cwd_list.add(git_repo.git_directory_location)
    finally:
        db.close()

async def update_cwd_list_run_pipeline(full_directory_location: str, temp_directory_location: str):
    initial_state: dict = get_initial_state(project_path=temp_directory_location)
    final_state = initial_state.copy()

    async for stream_chunk in run_the_pipeline(initial_state=initial_state, final_state=final_state):
        pass

    iteration_count : int = final_state['iteration']
    vuln_count : int = 0
    compiler_success : bool = final_state['compiler_success']

    compile_status = final_state.get("status", "unknown")
    compile_msg = final_state.get("final_message", "")
    vuln_summary = final_state.get("vuln_summary", "")

    if compile_status == "success":
        status_line = "✅ Compilation succeeded — all errors resolved!"
    elif compile_status == "abort":
        status_line = "⚠️ Max iterations reached — partial fixes applied."
    elif compile_status == "escalate":
        status_line = "⚠️ Agent escalating — repeating errors need manual review."
    else:
        status_line = f"Status: {compile_status}"

    reply_parts = [status_line]
    if vuln_summary:
        reply_parts.append(f"\n{vuln_summary}")
    if compile_msg:
        reply_parts.append(f"\n{compile_msg}")
    full_diff = final_state.get("full_diff", "").strip()
    attachments = ''
    if full_diff:
        reply_parts.append("\n**Code Changes Applied:**\n```diff\n" + full_diff + "\n```")
        summary_list = extract_diff_summary(full_diff)
        if summary_list:
            import json
            reply_parts.append("\n**Files Changed Summary:**\n```diffsummary\n" + json.dumps(summary_list) + "\n```")

        try:
            from app.process.code_compiler_tools import create_pdf_for_changes, update_metadata_excel
            pdf_generation = create_pdf_for_changes(full_diff) # file_name

            attachments = f'exports/{pdf_generation}'

            vuln_updates = final_state.get("vuln_updates", [])
            vuln_count = len(vuln_updates)
            excel_link = update_metadata_excel(vuln_updates)
            attachments = attachments + f",exports/{excel_link}"

        except Exception as e:
            print(e)

    url = get_url_location(location=temp_directory_location)

    normalized_path = os.path.normpath(full_directory_location)

    folder_name = os.path.basename(normalized_path)

    spring_fix_result = SpringFixResult(code_repo_location=url, project_name=folder_name,
                                        attachments=attachments, iteration_count=iteration_count, vuln_count=vuln_count)

    from app.workers.kafka_consumers import send_email
    await send_email(event=spring_fix_result)

    cwd_list.add(full_directory_location)

def extract_diff_summary(full_diff: str) -> list:
    summary = []
    current_file = None
    added = 0
    removed = 0
    for line in full_diff.splitlines():
        if line.startswith("+++ b/") or line.startswith("+++ "):
            if current_file:
                summary.append({"file": current_file, "added": added, "removed": removed})
            current_file = line[4:].lstrip("b/") if line.startswith("+++ b/") else line[4:]
            if current_file == "/dev/null":
                current_file = None
            added = 0
            removed = 0
        elif line.startswith("+") and not line.startswith("+++"):
            added += 1
        elif line.startswith("-") and not line.startswith("---"):
            removed += 1
    if current_file:
        summary.append({"file": current_file, "added": added, "removed": removed})
    return summary