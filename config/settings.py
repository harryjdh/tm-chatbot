import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

# Load environment variables from BASE_DIR/.env for local/dev runs
load_dotenv(BASE_DIR / ".env")


def env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def env_csv(name: str, default: str = "") -> list[str]:
    raw = os.getenv(name, default)
    normalized = raw.replace("\n", ",").replace(";", ",")
    return [item.strip() for item in normalized.split(",") if item.strip()]

SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "dev-secret")
DEBUG = os.getenv("DJANGO_DEBUG", "1") == "1"
ALLOWED_HOSTS = [h for h in os.getenv("ALLOWED_HOSTS", "*").split(",") if h]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "corsheaders",
    "rest_framework",
    "pgvector.django",
    "core",
    "accounts",
    "analysis",
    "psy",
    "selfcheck",
    "quests",
    "sns_integration",
    "app_settings",
    "apps.docs",
    "apps.rag",
    "apps.chat",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    }
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.getenv("DB_NAME", os.getenv("POSTGRES_DB", "damacorch")),
        "USER": os.getenv("DB_USER", os.getenv("POSTGRES_USER", "damacorch")),
        "PASSWORD": os.getenv("DB_PASSWORD", os.getenv("POSTGRES_PASSWORD", "damacorch")),
        "HOST": os.getenv("DB_HOST", "localhost"),
        "PORT": int(os.getenv("DB_PORT", "5432")),
    }
}

AUTH_PASSWORD_VALIDATORS = []

LANGUAGE_CODE = "ko-kr"
TIME_ZONE = "Asia/Seoul"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

COGNITO_REGION = os.getenv("COGNITO_REGION", "")
COGNITO_USER_POOL_ID = os.getenv("COGNITO_USER_POOL_ID", "")
COGNITO_APP_CLIENT_ID = os.getenv("COGNITO_APP_CLIENT_ID", "")
COGNITO_APP_CLIENT_SECRET = os.getenv("COGNITO_APP_CLIENT_SECRET", "")

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "core.auth.CognitoJWTAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
}

CORS_ALLOW_ALL_ORIGINS = True

BEDROCK_REGION = os.getenv("BEDROCK_REGION", "ap-northeast-2")
BEDROCK_LLM_MODEL_ID = os.getenv("BEDROCK_LLM_MODEL_ID", "anthropic.claude-3-5-haiku-20241022-v1:0")
BEDROCK_LLM_PROVIDER = os.getenv("BEDROCK_LLM_PROVIDER", "")
BEDROCK_EMBED_MODEL_ID = os.getenv("BEDROCK_EMBED_MODEL_ID", "amazon.titan-embed-text-v2:0")
MOCK_BEDROCK = env_bool("MOCK_BEDROCK", True)

QUEST_BACKEND_MODE = os.getenv("QUEST_BACKEND_MODE", "local").strip().lower()
QUEST_API_BASE_URL = os.getenv("QUEST_API_BASE_URL", "").strip()
QUEST_API_BEARER_TOKEN = os.getenv("QUEST_API_BEARER_TOKEN", "").strip()
QUEST_API_TIMEOUT_SEC = float(os.getenv("QUEST_API_TIMEOUT_SEC", "5"))
QUEST_API_ACTIVE_PATH = os.getenv("QUEST_API_ACTIVE_PATH", "/api/quests/active").strip()
QUEST_API_PROGRESS_PATH = os.getenv("QUEST_API_PROGRESS_PATH", "").strip()
QUEST_API_REGEN_PATH = os.getenv("QUEST_API_REGEN_PATH", "/api/quests/regen").strip()
QUEST_API_DIFFICULTY_PATH = os.getenv("QUEST_API_DIFFICULTY_PATH", "").strip()
QUEST_API_EVENT_PATH = os.getenv("QUEST_API_EVENT_PATH", "").strip()

RAG_EMBEDDING_DIM = int(os.getenv("RAG_EMBEDDING_DIM", "1024"))
RAG_TOP_K = int(os.getenv("RAG_TOP_K", "4"))
RAG_FETCH_K = int(os.getenv("RAG_FETCH_K", "12"))
RAG_BOOTSTRAP_ON_STARTUP = env_bool("RAG_BOOTSTRAP_ON_STARTUP", False)
RAG_BOOTSTRAP_FORCE_REINGEST = env_bool("RAG_BOOTSTRAP_FORCE_REINGEST", False)
RAG_BOOTSTRAP_S3_URIS = env_csv("RAG_BOOTSTRAP_S3_URIS", "")

ASYNC_INGEST = os.getenv("ASYNC_INGEST", "true").lower() in ("1", "true", "yes", "on")
USE_CELERY = os.getenv("USE_CELERY", "false").lower() in ("1", "true", "yes", "on")
CELERY_BROKER_URL = os.getenv("CELERY_BROKER_URL", "redis://localhost:6379/0")
CELERY_RESULT_BACKEND = os.getenv("CELERY_RESULT_BACKEND", "redis://localhost:6379/1")

S3_DOCUMENT_BUCKET = os.getenv("S3_DOCUMENT_BUCKET", "")

CHAT_ALLOW_ANONYMOUS = os.getenv("CHAT_ALLOW_ANONYMOUS", "0").lower() in ("1", "true", "yes", "on")
CHAT_ACTIVITY_AGENT_ENABLED = env_bool("CHAT_ACTIVITY_AGENT_ENABLED", True)
CHAT_QUEST_COACH_AGENT_ENABLED = env_bool("CHAT_QUEST_COACH_AGENT_ENABLED", True)
CHAT_WEEKLY_REVIEW_AGENT_ENABLED = env_bool("CHAT_WEEKLY_REVIEW_AGENT_ENABLED", True)
CHAT_SAFETY_AGENT_ENABLED = env_bool("CHAT_SAFETY_AGENT_ENABLED", True)
CHAT_SHOPPING_AGENT_ENABLED = env_bool("CHAT_SHOPPING_AGENT_ENABLED", True)
CHAT_AGENT_FRAMEWORK = os.getenv("CHAT_AGENT_FRAMEWORK", "langchain").strip().lower()
CHAT_FACT_SEARCH_ENABLED = env_bool("CHAT_FACT_SEARCH_ENABLED", True)
CHAT_FACT_SEARCH_PROVIDER = os.getenv("CHAT_FACT_SEARCH_PROVIDER", "wikipedia").strip().lower()
CHAT_FACT_SEARCH_TIMEOUT_SEC = float(os.getenv("CHAT_FACT_SEARCH_TIMEOUT_SEC", "3.0"))
CHAT_WEB_SEARCH_ENABLED = env_bool("CHAT_WEB_SEARCH_ENABLED", False)
CHAT_WEB_SEARCH_TIMEOUT_SEC = float(os.getenv("CHAT_WEB_SEARCH_TIMEOUT_SEC", "4.0"))
CHAT_WEB_SEARCH_MAX_RESULTS = int(os.getenv("CHAT_WEB_SEARCH_MAX_RESULTS", "5"))
CHAT_WEB_SEARCH_PROVIDER = os.getenv("CHAT_WEB_SEARCH_PROVIDER", "tavily").strip().lower()
CHAT_WEB_SEARCH_BASE_URL = os.getenv("CHAT_WEB_SEARCH_BASE_URL", "https://duckduckgo.com/html/").strip()
CHAT_WEB_SEARCH_ALLOWED_DOMAINS = env_csv("CHAT_WEB_SEARCH_ALLOWED_DOMAINS", "")
CHAT_WEB_SEARCH_TAVILY_API_URL = os.getenv("CHAT_WEB_SEARCH_TAVILY_API_URL", "https://api.tavily.com/search").strip()
CHAT_WEB_SEARCH_TAVILY_API_KEY = os.getenv("CHAT_WEB_SEARCH_TAVILY_API_KEY", "").strip()
CHAT_WEB_SEARCH_TAVILY_SEARCH_DEPTH = os.getenv("CHAT_WEB_SEARCH_TAVILY_SEARCH_DEPTH", "basic").strip().lower()
CHAT_WEB_SEARCH_TAVILY_TOPIC = os.getenv("CHAT_WEB_SEARCH_TAVILY_TOPIC", "general").strip().lower()
CHAT_WEB_SEARCH_TAVILY_INCLUDE_ANSWER = env_bool("CHAT_WEB_SEARCH_TAVILY_INCLUDE_ANSWER", False)
CHAT_CONTEXT_TOOLS_ENABLED = env_bool("CHAT_CONTEXT_TOOLS_ENABLED", True)
CHAT_CONTEXT_TOOL_TIMEOUT_SEC = float(os.getenv("CHAT_CONTEXT_TOOL_TIMEOUT_SEC", "4.0"))

CATALOG_SEARCH_ENABLED = env_bool("CATALOG_SEARCH_ENABLED", True)
CATALOG_SEARCH_TIMEOUT_SEC = float(os.getenv("CATALOG_SEARCH_TIMEOUT_SEC", "3.0"))
CATALOG_BOOK_PROVIDER = os.getenv("CATALOG_BOOK_PROVIDER", "google_books").strip().lower()
CATALOG_GAME_PROVIDER = os.getenv("CATALOG_GAME_PROVIDER", "steam").strip().lower()
CATALOG_MUSIC_PROVIDER = os.getenv("CATALOG_MUSIC_PROVIDER", "itunes").strip().lower()
CATALOG_GOOGLE_BOOKS_API_URL = os.getenv("CATALOG_GOOGLE_BOOKS_API_URL", "https://www.googleapis.com/books/v1/volumes").strip()
CATALOG_STEAM_SEARCH_API_URL = os.getenv("CATALOG_STEAM_SEARCH_API_URL", "https://store.steampowered.com/api/storesearch").strip()
CATALOG_ITUNES_SEARCH_API_URL = os.getenv("CATALOG_ITUNES_SEARCH_API_URL", "https://itunes.apple.com/search").strip()
