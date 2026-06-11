import logging
from pathlib import Path

# Removed BackgroundTasks, Form
from fastapi import File, UploadFile
from fastapi_mail import ConnectionConfig, MessageSchema, MessageType, FastMail
from typing import List, Optional
from faststream import FastStream, AckPolicy
from faststream.kafka import KafkaBroker, KafkaMessage
from pydantic.v1 import EmailStr

from app.core.config import settings
from app.schedulers.git_puller import update_cwd_list_run_pipeline
from app.services.admin.git_repo_services import archival_and_download_file
from app.workers.models import SpringFixKafka, SpringFixResult
from app.db_configs.db_configuration import SessionLocal
from app.repository.git_repo_repository import GitRepoRepository

broker = KafkaBroker(settings.kafka_bootstrap_servers)
app = FastStream(broker)

@broker.subscriber(
    "spring_fix",
    group_id="analytics_service_group",
    ack_policy=AckPolicy.MANUAL,
)
async def process_user_event(
    msg: KafkaMessage,
) -> None:
    try:
        raw = msg.body.decode("utf-8")
        event = SpringFixKafka.model_validate_json(raw)
        await update_cwd_list_run_pipeline(full_directory_location=event.full_directory_location, temp_directory_location=event.temp_directory_location)

        # Update project status from 0 to 1
        db = SessionLocal()
        try:
            repo = GitRepoRepository(db)
            git_repo = await repo.find_by_directory_location(event.full_directory_location)
            if git_repo:
                git_repo.status = 1
                db.commit()
                logging.info(f"Updated status to 1 for directory {event.full_directory_location}")
        finally:
            db.close()

        await msg.ack()

    except Exception as e:
        logging.error(f"Failed to process: {e}", exc_info=True)
        await msg.ack()


@broker.subscriber(
    "spring_fix_result",
    group_id="analytics_service_group",
    ack_policy=AckPolicy.MANUAL,
)
async def process_user_event(
    msg: KafkaMessage,
) -> None:
    try:
        raw = msg.body.decode("utf-8")
        event = SpringFixResult.model_validate_json(raw)

        template_data = {
            "number": '1',
            "project_name": 'project_1',
            "number_of_loops": '2',
            "download_link":f'http://localhost:8000/git/download-projet/{event.code_repo_location}',
        }

        await send_advanced_email(
            email_to="naseefrahman90@gmail.com",
            subject="Action Required: Baseline Compile Failure",
            recipient_name="Admin",
            custom_message="This is a simulated execution.",
            template_data=template_data
        )
    except Exception as e:
        logging.error(f"Failed to process: {e}", exc_info=True)
        await msg.ack()


TEMPLATE_FOLDER = settings.template_folder

conf = ConnectionConfig(
    MAIL_USERNAME="naseedrahman@gmail.com",
    MAIL_PASSWORD="yniuuahwarhbduuf",
    MAIL_FROM="naseedrahman@gmail.com",
    MAIL_PORT=587,
    MAIL_SERVER="smtp.gmail.com",
    MAIL_STARTTLS=True,
    MAIL_SSL_TLS=False,
    USE_CREDENTIALS=True,
    VALIDATE_CERTS=True,
    TEMPLATE_FOLDER=TEMPLATE_FOLDER
)

async def file_to_uploadfile(file_path: str) -> UploadFile:
    path = Path(file_path)
    return UploadFile(filename=path.name, file=open(path, "rb"))

async def send_email(event: SpringFixResult) -> None:
    template_data = {
        "number": event.vuln_count,
        "project_name": event.project_name,
        "number_of_loops": event.iteration_count,
    }

    attachments = [f'{settings.git_repo_directory}/{event.code_repo_location}/pom.xml']

    archived_location : str = await archival_and_download_file(location=f'{settings.git_repo_directory}/{event.code_repo_location}')

    if archived_location:
        attachments.append(archived_location)

    # Add additional attachments if they exist
    if event.attachments:
        # Assuming event.attachments is a comma-separated string
        additional_files = event.attachments.split(",")
        attachments.extend(additional_files)

    await send_advanced_email(
        email_to=settings.email_to,
        subject="Action Required: Baseline Compile Failure",
        template_data=template_data,
        attachments=attachments
    )


async def send_advanced_email(
        email_to: EmailStr,
        subject: str,
        template_data:dict,
        attachments: Optional[list[str]] = None
):
    upload_files = []
    if attachments:
        for path in attachments:
            upload_files.append(await file_to_uploadfile(path))

    message = MessageSchema(
        subject=subject,
        recipients=[email_to],
        template_body=template_data,
        subtype=MessageType.html,
        attachments=upload_files if upload_files else None,
    )

    fm = FastMail(conf)

    try:
        await fm.send_message(message, template_name="remediation_success.html")
        print("Mail actually sent to SMTP server successfully")
    except Exception as e:
        # Better error logging to catch SMTP issues
        logging.error(f"Failed to send email: {e}")

    return {
        "message": "Email processed."
    }