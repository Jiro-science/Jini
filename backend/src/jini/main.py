"""Point d'entrée de l'API : assemble les modules sous le préfixe /api."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from fastapi import Depends, FastAPI
from fastapi.exceptions import RequestValidationError
from sqlalchemy.exc import IntegrityError

from jini.assets.routes import router as assets_router
from jini.bootstrap.routes import router as bootstrap_router
from jini.budgets.routes import router as budgets_router
from jini.capital.amounts import AmountTooSmallError, CentimesError
from jini.capital.contributions import router as contributions_router
from jini.capital.export_routes import router as export_router
from jini.capital.import_routes import router as import_router
from jini.capital.program_routes import router as programs_router
from jini.capital.routes import router as capital_router
from jini.capital.sheet_routes import router as sheet_router
from jini.capital.verification import router as verification_router
from jini.capital.workbook_routes import router as workbook_router
from jini.circuits.routes import router as circuits_router
from jini.commitments.routes import router as commitments_router
from jini.company_settings.routes import router as settings_router
from jini.config import Settings, get_settings
from jini.decisions.routes import router as decisions_router
from jini.dividends.routes import router as dividends_router
from jini.documents.routes import router as templates_router
from jini.expense_requests.payees import router as expense_payees_router
from jini.expense_requests.routes import router as expense_requests_router
from jini.expenses.payout import router as payout_router
from jini.expenses.routes import router as expenses_router
from jini.factor_resets.routes import router as factor_resets_router
from jini.files.routes import router as files_router
from jini.files.storage import FileStore
from jini.guide.routes import router as guide_router
from jini.health.routes import router as health_router
from jini.http.frontend import Frontend
from jini.http.origin import OriginCheck
from jini.http.request import (
    RequestHandling,
    already_done_handler,
    amount_too_small_handler,
    centimes_handler,
    refuse_nul,
    validation_error_handler,
)
from jini.http.route_check import check_routes
from jini.http.security_headers import SecurityHeaders
from jini.identity.oidc import OidcProvider
from jini.identity.permissions import waive_passkeys
from jini.identity.routes import router as identity_router
from jini.identity.zitadel_accounts import PasskeyRegistry
from jini.loans.routes import router as loans_router
from jini.log_config import configure_logging
from jini.mail import MailSender, make_sender
from jini.messaging.activity import router as message_activity_router
from jini.messaging.admin_routes import router as message_admin_router
from jini.messaging.banner_routes import router as message_banners_router
from jini.messaging.comfort import router as messaging_comfort_router
from jini.messaging.former import router as messaging_former_router
from jini.messaging.later_routes import router as messaging_later_router
from jini.messaging.poll_routes import router as message_polls_router
from jini.messaging.profile_routes import router as message_profile_router
from jini.messaging.receipts import router as message_receipts_router
from jini.messaging.reports import router as message_reports_router
from jini.messaging.routes import router as messaging_router
from jini.messaging.team_routes import router as message_teams_router
from jini.monthly.routes import router as monthly_router
from jini.objectives.routes import router as objectives_router
from jini.organisation.photos import router as photos_router
from jini.organisation.routes import router as organisation_router
from jini.partners.routes import router as partners_router
from jini.payroll.routes import router as payroll_router
from jini.people.routes import router as people_router
from jini.people.signup_routes import router as signup_router
from jini.people.support_routes import router as support_router
from jini.revenues.routes import router as revenues_router
from jini.signatures.convert import router as convert_router
from jini.signatures.routes import router as signatures_router
from jini.statutes.routes import router as statutes_router
from jini.todo.routes import router as todo_router
from jini.vault.readings import router as vault_readings_router
from jini.vault.routes import router as vault_router

API_PREFIX = "/api"


@asynccontextmanager
async def startup(app: FastAPI) -> AsyncIterator[None]:
    # Uvicorn configure ses journaux avant de démarrer l'application : on les remplace ici.
    configure_logging()
    # Refus par défaut : une route sans permission ni schéma déclarés n'est jamais servie.
    check_routes(app)
    yield
    hub = getattr(app.state, "messaging_hub", None)
    if hub is not None:
        hub.stop()


def _clock() -> datetime:
    return datetime.now(UTC)


def create_app(
    settings: Settings | None = None,
    oidc_provider: OidcProvider | None = None,
    mail_sender: MailSender | None = None,
    passkey_registry: PasskeyRegistry | None = None,
    file_store: FileStore | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    settings.require_file_storage()
    settings.require_message_keys()
    waive_passkeys(settings)
    docs = settings.api_docs_enabled
    app = FastAPI(
        title="Jini",
        docs_url=f"{API_PREFIX}/docs" if docs else None,
        redoc_url=None,
        openapi_url=f"{API_PREFIX}/openapi.json" if docs else None,
        lifespan=startup,
        dependencies=[Depends(refuse_nul)],
    )
    app.state.settings = settings
    app.state.clock = _clock
    app.state.oidc_provider = oidc_provider or OidcProvider(settings)
    app.state.mail_sender = mail_sender or make_sender(settings)
    # Client Zitadel des passkeys, créé au premier usage s'il n'est pas fourni (ADR-0023).
    app.state.passkey_registry = passkey_registry
    # Bucket des fichiers, créé au premier usage s'il n'est pas fourni (#21).
    app.state.file_store = file_store
    app.include_router(health_router, prefix=API_PREFIX)
    app.include_router(identity_router, prefix=API_PREFIX)
    app.include_router(organisation_router, prefix=API_PREFIX)
    app.include_router(photos_router, prefix=API_PREFIX)
    app.include_router(bootstrap_router, prefix=API_PREFIX)
    app.include_router(files_router, prefix=API_PREFIX)
    app.include_router(capital_router, prefix=API_PREFIX)
    app.include_router(contributions_router, prefix=API_PREFIX)
    app.include_router(verification_router, prefix=API_PREFIX)
    app.include_router(import_router, prefix=API_PREFIX)
    app.include_router(workbook_router, prefix=API_PREFIX)
    app.include_router(todo_router, prefix=API_PREFIX)
    app.include_router(decisions_router, prefix=API_PREFIX)
    app.include_router(expenses_router, prefix=API_PREFIX)
    app.include_router(expense_requests_router, prefix=API_PREFIX)
    app.include_router(expense_payees_router, prefix=API_PREFIX)
    app.include_router(payout_router, prefix=API_PREFIX)
    app.include_router(commitments_router, prefix=API_PREFIX)
    app.include_router(budgets_router, prefix=API_PREFIX)
    app.include_router(loans_router, prefix=API_PREFIX)
    app.include_router(programs_router, prefix=API_PREFIX)
    app.include_router(sheet_router, prefix=API_PREFIX)
    app.include_router(revenues_router, prefix=API_PREFIX)
    app.include_router(statutes_router, prefix=API_PREFIX)
    app.include_router(dividends_router, prefix=API_PREFIX)
    app.include_router(export_router, prefix=API_PREFIX)
    app.include_router(settings_router, prefix=API_PREFIX)
    app.include_router(monthly_router, prefix=API_PREFIX)
    app.include_router(people_router, prefix=API_PREFIX)
    app.include_router(assets_router, prefix=API_PREFIX)
    app.include_router(objectives_router, prefix=API_PREFIX)
    app.include_router(guide_router, prefix=API_PREFIX)
    app.include_router(vault_router, prefix=API_PREFIX)
    app.include_router(vault_readings_router, prefix=API_PREFIX)
    app.include_router(partners_router, prefix=API_PREFIX)
    app.include_router(factor_resets_router, prefix=API_PREFIX)
    app.include_router(circuits_router, prefix=API_PREFIX)
    app.include_router(signatures_router, prefix=API_PREFIX)
    app.include_router(convert_router, prefix=API_PREFIX)
    app.include_router(templates_router, prefix=API_PREFIX)
    app.include_router(payroll_router, prefix=API_PREFIX)
    app.include_router(signup_router, prefix=API_PREFIX)
    app.include_router(support_router, prefix=API_PREFIX)
    app.include_router(messaging_router, prefix=API_PREFIX)
    app.include_router(message_receipts_router, prefix=API_PREFIX)
    app.include_router(message_teams_router, prefix=API_PREFIX)
    app.include_router(message_admin_router, prefix=API_PREFIX)
    app.include_router(message_activity_router, prefix=API_PREFIX)
    app.include_router(message_banners_router, prefix=API_PREFIX)
    app.include_router(message_profile_router, prefix=API_PREFIX)
    app.include_router(messaging_comfort_router, prefix=API_PREFIX)
    app.include_router(message_polls_router, prefix=API_PREFIX)
    app.include_router(messaging_later_router, prefix=API_PREFIX)
    app.include_router(messaging_former_router, prefix=API_PREFIX)
    app.include_router(message_reports_router, prefix=API_PREFIX)
    app.add_exception_handler(RequestValidationError, validation_error_handler)
    app.add_exception_handler(AmountTooSmallError, amount_too_small_handler)
    app.add_exception_handler(CentimesError, centimes_handler)
    app.add_exception_handler(IntegrityError, already_done_handler)
    # Le dernier middleware ajouté s'exécute en premier. De l'extérieur vers l'intérieur :
    # en-têtes de sécurité (sur toute réponse, erreurs comprises) → identifiant de requête et
    # erreurs inattendues → contrôle d'origine → routes.
    # Frontend compilé dans l'image Render ; en local, sans dossier dist, l'API reste seule.
    app.add_middleware(Frontend, directory="/app/frontend")
    app.add_middleware(OriginCheck, allowed_origin=settings.app_url)
    app.add_middleware(RequestHandling)
    app.add_middleware(SecurityHeaders)
    check_routes(app)
    return app


app = create_app()
