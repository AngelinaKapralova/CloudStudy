from celery import Celery
import os
import logging

logging.basicConfig(level=logging.INFO)
celery = Celery("lms_worker", broker=os.getenv("REDIS_URL", "redis://redis:6379/0"))

@celery.task(name="tasks.enrollment_notice")
def enrollment_notice(email: str, course_id: int):
    logging.info("Новая запись на курс: email=%s course_id=%s", email, course_id)
    return {"email": email, "course_id": course_id, "status": "processed"}
