"""
Configurações do projeto Belletti Cards Universe — PDV.

Local: usa SQLite automaticamente (nenhuma configuração extra).
Railway: defina a variável de ambiente DATABASE_URL (o Railway já
cria isso sozinho quando você adiciona um serviço PostgreSQL) e
SECRET_KEY. O sistema detecta e troca para PostgreSQL sozinho.
"""

from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured
from decouple import Csv, config

BASE_DIR = Path(__file__).resolve().parent.parent

DEBUG = config("DEBUG", default=False, cast=bool)

SECRET_KEY = config(
    "SECRET_KEY",
    default="django-insecure-local-development-only" if DEBUG else "",
)
if not DEBUG and (
    len(SECRET_KEY) < 50
    or len(set(SECRET_KEY)) < 5
    or SECRET_KEY.startswith("django-insecure-")
):
    raise ImproperlyConfigured("Configure uma SECRET_KEY forte e exclusiva para este ambiente.")

DATABASE_URL = config("DATABASE_URL", default="").strip()
if not DEBUG and not DATABASE_URL:
    raise ImproperlyConfigured("DATABASE_URL PostgreSQL obrigatória com DEBUG=False.")

if not DEBUG:
    # Endurecimentos de segurança que só fazem sentido em produção
    # (o Railway já serve tudo em HTTPS, então isso é seguro de
    # ativar). Em desenvolvimento local (DEBUG=True) isso ficaria
    # desligado, senão o login pararia de funcionar por HTTP simples.
    SECURE_SSL_REDIRECT = True
    SECURE_REDIRECT_EXEMPT = [r"^healthz/$"]
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

ALLOWED_HOSTS = config(
    "ALLOWED_HOSTS", default="localhost,127.0.0.1", cast=Csv()
)
if DEBUG:
    # Em desenvolvimento local, libera acesso de qualquer dispositivo na
    # mesma rede (ex: celular testando o PDV) — nunca em produção, já
    # que lá DEBUG=False e isso não se aplica.
    ALLOWED_HOSTS.append("*")
# O Railway expõe o domínio público nesta variável — já liberamos automaticamente.
RAILWAY_DOMAIN = config("RAILWAY_PUBLIC_DOMAIN", default="")
if RAILWAY_DOMAIN:
    ALLOWED_HOSTS.append(RAILWAY_DOMAIN)
    ALLOWED_HOSTS.append("healthcheck.railway.app")

CSRF_TRUSTED_ORIGINS = config(
    "CSRF_TRUSTED_ORIGINS", default="", cast=Csv()
)
if RAILWAY_DOMAIN:
    CSRF_TRUSTED_ORIGINS.append(f"https://{RAILWAY_DOMAIN}")


INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "catalogo",
    "vendas",
    "financeiro",
    "relatorios",
    "suprimentos",
    "auditoria",
    "notificacoes",
    "crm",
    "aprovacoes",
    "cozinha",
    "seguranca",
    "core",
    "tcg_hunter",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "seguranca.middleware.RateLimitEIPBloqueadoMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "seguranca.middleware.ControleDeAreaMiddleware",
    "seguranca.middleware.AtualizarSessaoAtivaMiddleware",
]

ROOT_URLCONF = "core.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "tcg_hunter.views.navigation",
                "core.studio_views.studio_navigation",
            ],
        },
    },
]

WSGI_APPLICATION = "core.wsgi.application"


# Banco de dados: SQLite local por padrão, PostgreSQL se DATABASE_URL existir
# (é isso que o Railway injeta automaticamente).
try:
    DATABASES = {
        "default": dj_database_url.parse(
            DATABASE_URL or f"sqlite:///{BASE_DIR / 'db.sqlite3'}",
            conn_max_age=600,
        )
    }
except (ValueError, KeyError) as exc:
    raise ImproperlyConfigured("DATABASE_URL inválida.") from None

if not DEBUG and DATABASES["default"]["ENGINE"] != "django.db.backends.postgresql":
    raise ImproperlyConfigured("O banco deve ser PostgreSQL com DEBUG=False.")


AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "pt-br"
TIME_ZONE = "America/Sao_Paulo"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]

# Arquivos legados continuam no MEDIA_ROOT. O recurso opcional guarda as
# fotos públicas no PostgreSQL e mantém os mesmos URLs.
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"
BELLETTI_MEDIA_PERSISTENTE = config("BELLETTI_MEDIA_PERSISTENTE", default=False, cast=bool)
BELLETTI_MEDIA_ORIGEM_LEGADA = config("BELLETTI_MEDIA_ORIGEM_LEGADA", default="").strip()
STORAGES = {
    "default": {
        "BACKEND": (
            "core.media_storage.ArmazenamentoImagensPersistentes" if BELLETTI_MEDIA_PERSISTENTE
            else "django.core.files.storage.FileSystemStorage"
        ),
    },
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
    },
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# E-mail: por padrão só imprime no console (bom pra testar localmente
# sem precisar configurar nada). Pra mandar e-mails de verdade, defina
# EMAIL_HOST, EMAIL_HOST_USER, EMAIL_HOST_PASSWORD no ambiente
# (funciona com Gmail, SendGrid, etc — veja o README).
EMAIL_HOST = config("EMAIL_HOST", default="")
EMAIL_BACKEND = config(
    "EMAIL_BACKEND",
    default="django.core.mail.backends.smtp.EmailBackend" if EMAIL_HOST
    else "django.core.mail.backends.console.EmailBackend",
)
EMAIL_PORT = config("EMAIL_PORT", default=587, cast=int)
EMAIL_HOST_USER = config("EMAIL_HOST_USER", default="")
EMAIL_HOST_PASSWORD = config("EMAIL_HOST_PASSWORD", default="")
EMAIL_USE_TLS = config("EMAIL_USE_TLS", default=True, cast=bool)
DEFAULT_FROM_EMAIL = config("DEFAULT_FROM_EMAIL", default="belletti@localhost")

# Prints de tela em alta resolução podem passar do limite padrão (2.5MB).
DATA_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024

# @login_required manda pra cá quando o usuário não está logado —
# tela de login própria, que funciona pra qualquer usuário ativo
# (vendedor não-staff incluso), diferente do /admin/login/ que exige
# is_staff=True.
LOGIN_URL = "/login/"
LOGIN_REDIRECT_URL = "/relatorios/"

# Belletti TCG Hunter is activated explicitly per environment.
TCG_HUNTER_ENABLED = config("TCG_HUNTER_ENABLED", default=False, cast=bool)
TCG_HUNTER_SCHEDULER = config("TCG_HUNTER_SCHEDULER", default=False, cast=bool)
TCG_HUNTER_LIGA_FEED_URL = config("TCG_HUNTER_LIGA_FEED_URL", default="")
TCG_HUNTER_LIGA_FEED_TOKEN = config("TCG_HUNTER_LIGA_FEED_TOKEN", default="")
TCG_HUNTER_OFFERS_FEED_URL = config("TCG_HUNTER_OFFERS_FEED_URL", default="")
TCG_HUNTER_OFFERS_FEED_TOKEN = config("TCG_HUNTER_OFFERS_FEED_TOKEN", default="")

TCG_HUNTER_COLLECTIONS = config("TCG_HUNTER_COLLECTIONS", default=config("BELLETTI_HOMOLOGACAO", default="") == "1", cast=bool)

BELLETTI_STUDIO_ENABLED = config(
    "BELLETTI_STUDIO_ENABLED", default=config("BELLETTI_HOMOLOGACAO", default="") == "1", cast=bool,
)
