FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# 시스템 의존성 (백엔드와 워커가 공통으로 사용하는 DB 클라이언트 및 빌드 도구)
RUN apt-get update \
  && apt-get install -y --no-install-recommends build-essential libpq-dev postgresql-client \
  && rm -rf /var/lib/apt/lists/*

# 종속성 설치 (requirements.txt에 gunicorn과 boto3/celery 등이 모두 포함되어야 함)
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY . /app

EXPOSE 8000

# [변경 포인트]
# 도커파일의 CMD는 "기본값"일 뿐입니다. 
# 쿠버네티스 배포 시 Helm의 'command' 설정이 이 CMD를 덮어씌우게 됩니다.
# 여기서는 가장 일반적인 백엔드 실행 명령을 적어두는 것이 관례입니다.
CMD ["python", "manage.py", "runserver", "0.0.0.0:8000"]