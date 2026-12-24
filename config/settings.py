import os
import sys
from pathlib import Path

from cryptography.fernet import Fernet
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export ") :]
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv(BASE_DIR / ".env")

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-only-change-me")
DEBUG = os.environ.get("DJANGO_DEBUG", "0") == "1"
ALLOWED_HOSTS = [
    host.strip()
    for host in os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,test.natiman.dev,content.natiman.dev").split(",")
    if host.strip()
]
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
USE_X_FORWARDED_HOST = True

# Dev-only Fernet key (32 zero bytes). Replace FIELD_ENCRYPTION_KEY outside local use.
FIELD_ENCRYPTION_KEY = os.environ.get(
    "FIELD_ENCRYPTION_KEY",
    "MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA=",
)
try:
    Fernet(
        FIELD_ENCRYPTION_KEY.encode()
        if isinstance(FIELD_ENCRYPTION_KEY, str)
        else FIELD_ENCRYPTION_KEY
    )
except Exception as exc:
    raise ImproperlyConfigured("FIELD_ENCRYPTION_KEY must be a urlsafe Fernet key") from exc

INSTALLED_APPS = [
    "corsheaders",
    "unfold",
    "unfold.contrib.filters",
    "unfold.contrib.forms",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "rest_framework.authtoken",
    "drf_spectacular",
    "django_celery_beat",
    "apps.core",
    "apps.ingestion",
    "apps.publishing",
    "apps.studio",
    "apps.dashboard",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

_running_tests = len(sys.argv) > 1 and sys.argv[1] == "test"
_db_host = os.environ.get("DB_HOST", "")
if _db_host and not _running_tests:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.mysql",
            "NAME": os.environ.get("DB_NAME", "content_engine"),
            "USER": os.environ.get("DB_USER", "content"),
            "PASSWORD": os.environ.get("DB_PASSWORD", "content"),
            "HOST": _db_host,
            "PORT": os.environ.get("DB_PORT", "3306"),
            "OPTIONS": {
                "charset": "utf8mb4",
                "init_command": "SET sql_mode='STRICT_TRANS_TABLES'",
            },
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"
PUBLIC_BASE_URL = os.environ.get("PUBLIC_BASE_URL", "").rstrip("/")
FILE_UPLOAD_MAX_MEMORY_SIZE = 15 * 1024 * 1024
DATA_UPLOAD_MAX_MEMORY_SIZE = 16 * 1024 * 1024
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LOGIN_REDIRECT_URL = "/admin/"

REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379/0")
CELERY_BROKER_URL = REDIS_URL
CELERY_RESULT_BACKEND = REDIS_URL
CELERY_BEAT_SCHEDULER = "django_celery_beat.schedulers:DatabaseScheduler"
CELERY_TIMEZONE = TIME_ZONE
CELERY_TASK_TRACK_STARTED = True
CELERY_TASK_ALWAYS_EAGER = _running_tests
CELERY_TASK_EAGER_PROPAGATES = _running_tests

CORS_ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get("CORS_ALLOWED_ORIGINS", "http://localhost:5173,https://content.natiman.dev").split(",")
    if origin.strip()
]
CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get(
        "CSRF_TRUSTED_ORIGINS",
        "http://localhost:8005,http://127.0.0.1:8005,http://localhost:5173,https://content.natiman.dev",
    ).split(",")
    if origin.strip()
]

REST_FRAMEWORK = {
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.TokenAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Content Engine API",
    "VERSION": "1.0.0",
}

UNFOLD = {
    "SITE_TITLE": "Content Engine",
    "SITE_HEADER": "Content Engine",
}

X_OAUTH_REDIRECT_URI = os.environ.get(
    "X_OAUTH_REDIRECT_URI",
    "https://content.natiman.dev/oauth/x/callback/",
)

SIGNAL_MIN_VIEWS = int(os.environ.get("SIGNAL_MIN_VIEWS", "0"))
SIGNAL_MIN_REPLIES = int(os.environ.get("SIGNAL_MIN_REPLIES", "0"))
POST_MIN_CHARS = int(os.environ.get("POST_MIN_CHARS", "80"))
SYNTHESIS_WINDOW_MINUTES = int(os.environ.get("SYNTHESIS_WINDOW_MINUTES", "180"))
TOKEN_OVERLAP_THRESHOLD = float(os.environ.get("TOKEN_OVERLAP_THRESHOLD", "0.25"))
SOCIAL_POLL_ITEM_LIMIT = int(os.environ.get("SOCIAL_POLL_ITEM_LIMIT", "10"))
CLUSTER_LOOKBACK_HOURS = int(os.environ.get("CLUSTER_LOOKBACK_HOURS", "48"))
CLUSTER_JACCARD_THRESHOLD = float(os.environ.get("CLUSTER_JACCARD_THRESHOLD", "0.45"))
CONTENT_MAX_USES = int(os.environ.get("CONTENT_MAX_USES", "1"))
CONTENT_TTL_HOURS = int(os.environ.get("CONTENT_TTL_HOURS", "168"))
SYNTHESIS_MAX_DRAFTS_PER_RUN = int(os.environ.get("SYNTHESIS_MAX_DRAFTS_PER_RUN", "3"))
RANK_SLATE_LIMIT = int(os.environ.get("RANK_SLATE_LIMIT", "10"))
RANK_CLUSTER_CAP = int(os.environ.get("RANK_CLUSTER_CAP", "2"))
RANK_TELEGRAM_QUOTA = int(os.environ.get("RANK_TELEGRAM_QUOTA", "4"))
RANK_X_QUOTA = int(os.environ.get("RANK_X_QUOTA", "4"))
RANK_RSS_QUOTA = int(os.environ.get("RANK_RSS_QUOTA", "4"))
RANK_SOCIAL_HALF_LIFE_HOURS = float(os.environ.get("RANK_SOCIAL_HALF_LIFE_HOURS", "6"))
RANK_RSS_HALF_LIFE_HOURS = float(os.environ.get("RANK_RSS_HALF_LIFE_HOURS", "24"))

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "INFO"},
    "loggers": {
        "httpx": {"level": "WARNING"},
        "httpcore": {"level": "WARNING"},
    },
}
