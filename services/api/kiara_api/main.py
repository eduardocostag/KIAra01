from __future__ import annotations

import asyncio
import logging
import os
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Any
from uuid import uuid4

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

import psycopg
from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import Response

from .adapters.conversations_demo import InMemoryConversationCommandRepository
from .adapters.demo import (
    DemoIdentityVerifier,
    InMemoryInboxRepository,
    UnconfiguredIdentityVerifier,
)
from .adapters.pipeline_memory import InMemoryPipelineRepository
from .application.conversations import ConversationCommands
from .channel_webhooks import create_channel_webhook_router
from .chat import create_chat_router
from .server_gateway import create_server_gateway_router
from .whatsapp_server import WhatsAppServerService, create_whatsapp_server_router
from .whatsapp_broadcast import BroadcastService, create_broadcast_router
from .whatsapp_cloud import WhatsAppCloudService, create_whatsapp_cloud_router
from .whatsapp_costs import WhatsAppCostService, create_whatsapp_costs_router
from .sdr import SdrService, create_sdr_router
from .db_admin import create_db_admin_router
from .admin_users import create_admin_users_router
from .chatwoot import create_chatwoot_router
from .competition import create_competition_router
from .competition_store import CompetitionRepository
from .config import ApiSettings
from .http.context import RequestContext
from .http.dependencies import authenticated_context
from .http.errors import ApiError
from .http.routes.conversations import create_conversation_router
from .http.routes.pipeline import create_pipeline_router
from .hunter import HunterRepository, create_hunter_router
from .instagram_content import create_instagram_content_router
from .integrations import IntegrationRepository, create_integration_router
from .platform import create_platform_router
from .ports.conversations import ConversationCommandRepository
from .ports.identity import IdentityVerifier
from .ports.inbox import InboxRepository
from .ports.pipeline import PipelineRepository
from .sales import SalesRepository, create_sales_router
from .results import ResultsRepository, create_results_router
from .knowledge import KnowledgeRepository, create_knowledge_router
from .memory import MemoryRepository, create_memory_router
from .learning import LearningService, create_learning_router
from .outreach_ai import OutreachAI, create_outreach_router
from .presencial import PresencialService, create_presencial_router
from .service_setup import ServiceSetupRepository, create_service_setup_router
from .marketing import MarketingRepository, create_marketing_public_router, create_marketing_router
from .marketing_reports import ReportRepository, add_public_report_routes, create_marketing_reports_router
from .marketing_publishing import PublishingService, create_publishing_router
from .web_push import PushService, create_push_router
from .whatsapp_health import WhatsAppHealthService
from .marketing_ads import AdsService, create_ads_router
from .marketing_ai import MarketingBrain, create_marketing_ai_router
from .marketing_autopilot import AutopilotService, create_autopilot_router
from .ads_browser import AdsBrowserService, create_ads_browser_router
from .marketing_campaign import CampaignService, create_campaign_router
from .team import TeamService, create_team_router
from .usage import UsageService, create_usage_router
from .social import SocialRepository, create_social_router
from .automation import AutomationRepository, create_automation_router
from .attendance import AttendanceService, create_attendance_router
from .lead_company import LeadCompanyRepository, create_lead_company_router
from .unified_inbox import UnifiedInboxRepository, create_unified_inbox_router
from .whatsapp_web import WhatsAppWebRepository, create_whatsapp_web_router
from .workspace import PostgresWorkspaceResetRepository, create_workspace_router

logger = logging.getLogger(__name__)


class CorrelationMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        incoming = request.headers.get("x-correlation-id", "").strip()
        correlation_id = (
            incoming
            if incoming and len(incoming) <= 128 and all(char.isalnum() or char in "-_." for char in incoming)
            else str(uuid4())
        )
        request.state.correlation_id = correlation_id
        response = await call_next(request)
        response.headers["X-Correlation-ID"] = correlation_id
        return response


class IdentityResponse(BaseModel):
    user_id: str
    membership_id: str
    organization: dict[str, str]
    role: str
    capabilities: list[str]


_CAPABILITIES = {
    "owner": ["inbox.read", "draft.create", "thread.qualify", "outbound.approve", "pipeline.write", "integrations.manage"],
    "admin": ["inbox.read", "draft.create", "thread.qualify", "outbound.approve", "pipeline.write", "integrations.manage"],
    "operator": ["inbox.read", "draft.create", "thread.qualify", "pipeline.write"],
    "viewer": ["inbox.read"],
}


def create_app(
    settings: ApiSettings | None = None,
    identity_verifier: IdentityVerifier | None = None,
    inbox_repository: InboxRepository | None = None,
    conversation_repository: ConversationCommandRepository | None = None,
    pipeline_repository: PipelineRepository | None = None,
) -> FastAPI:
    config = settings or ApiSettings.from_env()
    config.validate()
    if identity_verifier is None:
        if config.demo_auth_enabled:
            identity_verifier = DemoIdentityVerifier()
        elif config.oidc_configured:
            from .adapters.identity_oidc import OidcIdentityVerifier

            identity_verifier = OidcIdentityVerifier(
                issuer=config.oidc_issuer or "",
                audience=config.oidc_audience or "",
                jwks_url=config.oidc_jwks_url or "",
                cache_ttl_seconds=config.oidc_jwks_cache_ttl_seconds,
            )
        else:
            identity_verifier = UnconfiguredIdentityVerifier()
    if config.database_url and not any(
        (inbox_repository, conversation_repository, pipeline_repository)
    ):
        from .adapters.postgres import PostgresRepository

        postgres = PostgresRepository(config.database_url)
        repository = postgres
        conversation_commands_repository = postgres
        pipeline_entries_repository = postgres
    else:
        repository = inbox_repository or InMemoryInboxRepository()
        conversation_commands_repository = (
            conversation_repository or InMemoryConversationCommandRepository()
        )
        pipeline_entries_repository = pipeline_repository or InMemoryPipelineRepository()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.identity_verifier = identity_verifier
        app.state.inbox_repository = repository
        app.state.conversation_repository = conversation_commands_repository
        app.state.pipeline_repository = pipeline_entries_repository
        app.state.settings = config
        yield

    # The interactive docs and the full API map stay off wherever the API is reachable from the internet.
    internal = config.environment in {"development", "test"} and not os.getenv("VERCEL")
    app = FastAPI(title="Kiara Intelligence API", version="0.1.0", lifespan=lifespan,
                  docs_url="/docs" if internal else None, redoc_url="/redoc" if internal else None,
                  openapi_url="/openapi.json" if internal else None)
    app.add_middleware(CorrelationMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(config.cors_origins),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "Idempotency-Key",
            "If-Match",
            "X-Kiara-Version",
            "X-Correlation-ID",
        ],
    )

    @app.exception_handler(ApiError)
    async def api_error_handler(request: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "request_id": request.state.correlation_id,
                    "details": exc.details,
                }
            },
        )

    @app.exception_handler(RequestValidationError)
    async def request_validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        correlation_id = getattr(request.state, "correlation_id", str(uuid4()))
        errors = exc.errors()
        first = errors[0] if errors else {}
        location = [str(part) for part in first.get("loc", ()) if part not in {"body", "query", "path", "header"}]
        field = (location[0] if location else "requisição").replace("-", "_")
        error_type = str(first.get("type") or "validation_error")
        guidance = {
            "query": (
                "hunter_query_invalid",
                "A descrição da pesquisa deve ter entre 2 e 300 caracteres.",
                "Ajuste o texto em ‘Descreva o cliente’ e tente novamente.",
            ),
            "location": (
                "hunter_location_invalid",
                "A cidade ou região deve ter no máximo 160 caracteres.",
                "Resuma a localização, por exemplo: Porto Alegre - RS.",
            ),
            "sources": (
                "hunter_sources_invalid",
                "Selecione de 1 a 4 fontes válidas: Web, Google Maps, Instagram e Facebook.",
                "Revise as fontes marcadas. Se todas já estiverem selecionadas, atualize a página; se persistir, contate o administrador com a referência abaixo.",
            ),
            "result_limit": (
                "hunter_result_limit_invalid",
                "O limite deve ser um número entre 1 e 100.",
                "Informe um limite entre 1 e 100 e tente novamente.",
            ),
            "market": (
                "hunter_market_invalid",
                "O tipo de público enviado pela interface não é válido.",
                "Atualize a página. Se persistir, contate o administrador com a referência abaixo.",
            ),
            "idempotency_key": (
                "idempotency_key_invalid",
                "A confirmação da pesquisa chegou sem um identificador válido.",
                "Tente confirmar novamente. Se persistir, contate o administrador com a referência abaixo.",
            ),
        }
        code, message, action = guidance.get(
            field,
            (
                "request_validation_failed",
                f"O campo ‘{field}’ não foi aceito pela API.",
                "Revise o valor informado e tente novamente. Se persistir, contate o administrador com a referência abaixo.",
            ),
        )
        logger.warning(
            "api.request_validation_failed request_id=%s method=%s path=%s field=%s validation_type=%s",
            correlation_id, request.method, request.url.path, field, error_type,
        )
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": code,
                    "message": message,
                    "request_id": correlation_id,
                    "details": {"field": field, "reason": error_type, "action": action, "retryable": False},
                }
            },
            headers={"X-Correlation-ID": correlation_id},
        )

    @app.exception_handler(psycopg.Error)
    async def database_error_handler(request: Request, exc: psycopg.Error) -> JSONResponse:
        correlation_id = getattr(request.state, "correlation_id", str(uuid4()))
        database_code = getattr(exc, "sqlstate", None)
        constraint_name = getattr(getattr(exc, "diag", None), "constraint_name", None)
        known_constraints = {
            "hunter_searches_result_limit_check": (
                "hunter_result_limit_invalid",
                "Informe um limite entre 1 e 100 resultados.",
            ),
            "hunter_searches_query_check": (
                "hunter_query_invalid",
                "A pesquisa deve conter entre 2 e 300 caracteres.",
            ),
            "hunter_searches_sources_check": (
                "hunter_sources_invalid",
                "Selecione entre 1 e 4 fontes de pesquisa.",
            ),
            "hunter_results_source_check": (
                "hunter_result_source_invalid",
                "Uma fonte retornou um identificador incompatível. Os demais resultados foram preservados; contate o administrador com a referência.",
            ),
            "integration_credentials_provider_check": (
                "integration_provider_invalid",
                "A integração informada não é suportada.",
            ),
        }
        if isinstance(exc, (psycopg.OperationalError, psycopg.InterfaceError)):
            status_code, code = 503, "database_unavailable"
            message = "O banco de dados está temporariamente indisponível. A operação pode ser repetida."
            retryable = True
        elif isinstance(
            exc,
            (
                psycopg.errors.SerializationFailure,
                psycopg.errors.DeadlockDetected,
                psycopg.errors.LockNotAvailable,
                psycopg.errors.QueryCanceled,
            ),
        ):
            status_code, code = 503, "database_busy"
            message = "O banco de dados estava ocupado e não concluiu a operação. Tente novamente."
            retryable = True
        elif isinstance(exc, psycopg.errors.UniqueViolation):
            status_code, code = 409, "resource_conflict"
            message = "Os dados já foram registrados ou foram alterados por outra operação."
            retryable = False
        elif isinstance(exc, psycopg.errors.ForeignKeyViolation):
            status_code, code = 409, "related_resource_missing"
            message = "Um registro necessário para concluir a operação não está mais disponível."
            retryable = False
        elif isinstance(exc, psycopg.errors.CheckViolation):
            status_code = 422
            code, message = known_constraints.get(
                constraint_name,
                (
                    "invalid_database_value",
                    "Os dados enviados não atendem às regras necessárias para esta operação.",
                ),
            )
            retryable = False
        elif isinstance(exc, (psycopg.errors.NotNullViolation, psycopg.DataError)):
            status_code, code = 422, "invalid_database_value"
            message = "Um campo obrigatório está ausente ou possui formato inválido."
            retryable = False
        elif isinstance(exc, psycopg.errors.InsufficientPrivilege):
            status_code, code = 503, "database_policy_rejected"
            message = "Uma política de segurança do banco rejeitou a operação. A ocorrência foi registrada."
            retryable = False
        else:
            status_code, code = 503, "database_operation_failed"
            message = "O banco de dados não conseguiu concluir a operação. A ocorrência foi registrada."
            retryable = True
        logger.exception(
            "api.database_error request_id=%s method=%s path=%s error_class=%s database_code=%s response_code=%s",
            correlation_id,
            request.method,
            request.url.path,
            type(exc).__name__,
            database_code,
            code,
        )
        headers = {"X-Correlation-ID": correlation_id}
        if retryable:
            headers["Retry-After"] = "2"
        return JSONResponse(
            status_code=status_code,
            content={
                "error": {
                    "code": code,
                    "message": message,
                    "request_id": correlation_id,
                    "details": {
                        "retryable": retryable,
                        **({"database_code": database_code} if database_code else {}),
                        **({"constraint": constraint_name} if constraint_name in known_constraints else {}),
                    },
                }
            },
            headers=headers,
        )

    @app.exception_handler(Exception)
    async def unexpected_error_handler(request: Request, exc: Exception) -> JSONResponse:
        correlation_id = getattr(request.state, "correlation_id", str(uuid4()))
        database_code = getattr(exc, "sqlstate", None)
        logger.exception(
            "api.unexpected_error request_id=%s method=%s path=%s error_class=%s database_code=%s",
            correlation_id, request.method, request.url.path, type(exc).__name__, database_code,
        )
        return JSONResponse(
            status_code=500,
            content={
                "error": {
                    "code": "internal_error",
                    "message": (
                        "A API encontrou um erro interno ao concluir a operação. "
                        "A ocorrência foi registrada para diagnóstico."
                    ),
                    "request_id": correlation_id,
                    # Internal details only off the internet; the log keeps them for diagnosis.
                    "details": ({"error_type": type(exc).__name__, **({"database_code": database_code} if database_code else {})}
                                if internal else {}),
                }
            },
            headers={"X-Correlation-ID": correlation_id},
        )

    @app.get("/health/live")
    async def live() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/health/ready")
    async def ready(request: Request) -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/v1/me", response_model=IdentityResponse)
    async def me(
        context: Annotated[RequestContext, Depends(authenticated_context)],
    ) -> IdentityResponse:
        return IdentityResponse(
            user_id=context.user_id,
            membership_id=context.membership_id,
            organization={
                "id": context.organization_id,
                "name": "Kiara Workspace",
                "slug": context.organization_id,
            },
            role=context.role,
            capabilities=_CAPABILITIES.get(context.role, ["inbox.read"]),
        )

    @app.get("/v1/inbox/threads")
    async def list_threads(
        request: Request,
        context: Annotated[RequestContext, Depends(authenticated_context)],
    ) -> dict[str, Any]:
        items = await request.app.state.inbox_repository.list_threads(context.organization_id)
        return {"items": items, "next_cursor": None, "has_more": False}

    @app.get("/v1/inbox/threads/{thread_id}")
    async def get_thread(
        thread_id: str,
        request: Request,
        context: Annotated[RequestContext, Depends(authenticated_context)],
    ) -> dict[str, Any]:
        item = await request.app.state.inbox_repository.get_thread(
            context.organization_id, thread_id
        )
        if item is None:
            raise ApiError(404, "thread_not_found", "Conversa não encontrada.")
        response = JSONResponse(content=item)
        response.headers["ETag"] = f'"{item["version"]}"'
        return response

    app.include_router(
        create_conversation_router(ConversationCommands(conversation_commands_repository))
    )
    app.include_router(create_pipeline_router(pipeline_entries_repository))
    app.include_router(create_platform_router(database_url=config.database_url))
    growth_db = PostgresRepository(config.database_url) if config.database_url else None
    usage_service = UsageService(growth_db) if growth_db else None
    knowledge_repository = KnowledgeRepository(growth_db) if growth_db else None
    memory_repository = MemoryRepository(growth_db) if growth_db else None
    learning_service = LearningService(growth_db) if growth_db else None
    app.state.team = TeamService(growth_db) if growth_db else None
    app.include_router(create_chat_router(usage=usage_service, knowledge=knowledge_repository.context if knowledge_repository else None,
                                       memory=memory_repository,
                                       patterns=learning_service.chat_block if learning_service else None))
    app.include_router(create_server_gateway_router())
    app.include_router(create_db_admin_router(PostgresRepository(config.database_url) if config.database_url else None))
    app.include_router(create_admin_users_router(growth_db))
    app.include_router(create_whatsapp_server_router(WhatsAppServerService(PostgresRepository(config.database_url) if config.database_url else None)))
    attendance = AttendanceService(
        PostgresRepository(config.database_url) if config.database_url else None,
        UnifiedInboxRepository(PostgresRepository(config.database_url), IntegrationRepository(PostgresRepository(config.database_url), config.integration_encryption_key) if config.integration_encryption_key else None)
        if config.database_url else None)
    app.include_router(create_attendance_router(attendance))
    cloud_vault = (IntegrationRepository(PostgresRepository(config.database_url), config.integration_encryption_key)
                   if config.database_url and config.integration_encryption_key else None)
    whatsapp_health = WhatsAppHealthService(PostgresRepository(config.database_url), cloud_vault) if cloud_vault else None
    app.include_router(create_whatsapp_cloud_router(WhatsAppCloudService(cloud_vault, on_inbound=attendance.handle_threads,
                                                                         health=whatsapp_health)))
    app.include_router(create_whatsapp_costs_router(WhatsAppCostService(
        PostgresRepository(config.database_url) if config.database_url else None,
        IntegrationRepository(PostgresRepository(config.database_url), config.integration_encryption_key)
        if config.database_url and config.integration_encryption_key else None)))
    app.include_router(create_instagram_content_router())
    app.include_router(create_whatsapp_web_router(WhatsAppWebRepository(PostgresRepository(config.database_url) if config.database_url else None)))
    app.include_router(create_social_router(SocialRepository(PostgresRepository(config.database_url) if config.database_url else None)))
    minute_ticks = {"attendance": attendance.tick}  # KIARA Marketing joins below when the database is configured
    if config.database_url:  # WhatsApp → Campanhas: an approved template to a group of contacts, sent in batches
        broadcast_service = BroadcastService(PostgresRepository(config.database_url), cloud_vault)
        app.include_router(create_broadcast_router(broadcast_service))
        minute_ticks["whatsapp_broadcasts"] = broadcast_service.tick
        # Agenda de verdade: the client's Google Calendar (free slots in the conversation, Kiara books when allowed)
        from .google_calendar import CalendarService, create_calendar_router
        from .service_actions import use_calendar
        calendar_service = CalendarService(PostgresRepository(config.database_url), cloud_vault)
        use_calendar(calendar_service)
        app.include_router(create_calendar_router(calendar_service))
    if whatsapp_health is not None:
        minute_ticks["whatsapp_health"] = whatsapp_health.tick
    app.include_router(create_automation_router(AutomationRepository(PostgresRepository(config.database_url) if config.database_url else None),
                                                also_tick=minute_ticks))
    if config.database_url:
        app.include_router(create_unified_inbox_router(UnifiedInboxRepository(PostgresRepository(config.database_url), IntegrationRepository(PostgresRepository(config.database_url), config.integration_encryption_key) if config.integration_encryption_key else None)))
        from .instagram_discovery import InstagramDiscovery, platform_organizations_from

        instagram_discovery = InstagramDiscovery(
            IntegrationRepository(PostgresRepository(config.database_url), config.integration_encryption_key)
            if config.integration_encryption_key else None,
            platform_organizations=platform_organizations_from(PostgresRepository(config.database_url)))
        hunter_repository = HunterRepository(PostgresRepository(config.database_url))
        app.include_router(hunter_router := create_hunter_router(hunter_repository, usage=usage_service,
                                                learning=learning_service, instagram=instagram_discovery))
        app.include_router(create_knowledge_router(knowledge_repository))
        app.include_router(create_memory_router(memory_repository))
        app.include_router(create_learning_router(learning_service))
        from .training_admin import TrainingService, create_training_router

        training_service = TrainingService(growth_db)
        if learning_service is not None:
            learning_service.training = training_service  # Obsidian training notes; suggested notes from won and lost deals
        app.include_router(create_training_router(training_service))
        app.include_router(create_outreach_router(OutreachAI(growth_db, usage=usage_service)))
        app.include_router(create_presencial_router(PresencialService(growth_db, usage=usage_service)))
        app.include_router(create_service_setup_router(ServiceSetupRepository(growth_db)))
        from .service_actions import ServiceRequestRepository, create_service_requests_router
        app.include_router(create_service_requests_router(ServiceRequestRepository(growth_db)))  # bookings, orders, tickets
        from .demo_site import DemoSites, create_demo_site_router
        app.include_router(create_demo_site_router(DemoSites(growth_db, usage=usage_service)))  # site demonstração for leads
        from .sales_forecast import SalesForecast, create_forecast_router
        app.include_router(create_forecast_router(SalesForecast(growth_db)))  # before /v1/deals/{id}: chance, forecast, win/loss
        from .closer import Deals, create_closer_router
        app.include_router(create_closer_router(Deals(growth_db)))  # Kiara Closer: deal sheet and tracked proposals
        from .agent import create_agent_router
        app.include_router(create_agent_router(usage=usage_service))  # "Peça para a Kiara": she does it herself
        marketing_vault = (IntegrationRepository(PostgresRepository(config.database_url), config.integration_encryption_key)
                           if config.integration_encryption_key else None)
        marketing_brain = MarketingBrain(marketing_vault)  # Muse when the agency connected it, Kiara's chain otherwise
        marketing_repository = MarketingRepository(growth_db)
        push_service = PushService(growth_db)
        if config.database_url:
            hunter_repository.push = push_service  # the weekly search tells the phone when new leads arrived
        if whatsapp_health is not None:
            whatsapp_health._push = push_service  # connection problems also reach the client's phone
        app.include_router(create_push_router(push_service))
        from .marketing_insights import InsightsService, create_insights_router
        from .marketing_meta_ads import MetaAdsService, create_meta_ads_router

        insights_service = InsightsService(growth_db, marketing_vault)
        meta_ads_service = MetaAdsService(growth_db, marketing_vault, insights_service, push=push_service)

        async def social_results(organization_id, client_id, first, last):
            # The month's real numbers from Meta (posts, followers) plus the WhatsApp ads, for the report.
            found = await insights_service.month_results(organization_id, client_id, first, last) or {}
            ads = await meta_ads_service.month_results(organization_id, client_id, first, last)
            if ads:
                found["meta_ads"] = ads
            return found or None

        app.include_router(create_insights_router(insights_service))
        app.include_router(create_meta_ads_router(meta_ads_service))
        app.include_router(create_marketing_router(marketing_repository, usage=usage_service, brain=marketing_brain.for_org,
                                                   learned=insights_service.learned))
        report_repository = ReportRepository(marketing_repository)
        ads_service = AdsService(growth_db, marketing_vault)
        app.include_router(create_marketing_reports_router(report_repository, usage=usage_service, brain=marketing_brain.for_org,
                                                           ads_results=ads_service.month_results, social_results=social_results))
        publishing_service = PublishingService(growth_db, marketing_vault, push=push_service)
        app.include_router(create_publishing_router(publishing_service))
        app.include_router(create_ads_router(ads_service))
        app.include_router(create_marketing_ai_router(marketing_brain))
        autopilot_service = AutopilotService(growth_db, report_repository, brain=marketing_brain.for_org,
                                             ads_results=ads_service.month_results, learned=insights_service.learned,
                                             social_results=social_results)
        app.include_router(create_autopilot_router(autopilot_service, usage=usage_service))
        ads_browser_service = AdsBrowserService(autopilot_service._postgres)
        app.include_router(create_campaign_router(CampaignService(autopilot_service, meta_ads=meta_ads_service, google=ads_service,
                                                                  ads_browser=ads_browser_service)))
        app.include_router(create_ads_browser_router(ads_browser_service))
        minute_ticks["marketing"] = publishing_service.tick
        minute_ticks["marketing_autopilot"] = autopilot_service.tick
        minute_ticks["marketing_ads"] = ads_service.tick
        minute_ticks["marketing_insights"] = insights_service.tick
        minute_ticks["marketing_meta_ads"] = meta_ads_service.tick
        if config.database_url:  # last on the minute: one queued lead search (the weekly routine runs with nobody online)
            minute_ticks["hunter"] = lambda: hunter_router.drain_one("minute-tick")
        marketing_public = create_marketing_public_router(marketing_repository)
        add_public_report_routes(marketing_public, report_repository)
        app.include_router(marketing_public)
        app.include_router(create_team_router(app.state.team))
        app.include_router(create_usage_router(usage_service))
        app.include_router(create_sdr_router(SdrService(
            PostgresRepository(config.database_url),
            UnifiedInboxRepository(PostgresRepository(config.database_url), IntegrationRepository(PostgresRepository(config.database_url), config.integration_encryption_key) if config.integration_encryption_key else None),
            WhatsAppServerService(PostgresRepository(config.database_url)), attendance=attendance)))
        if config.integration_encryption_key:
            integration_repository = IntegrationRepository(PostgresRepository(config.database_url), config.integration_encryption_key)
            app.include_router(create_integration_router(integration_repository))
            app.include_router(create_chatwoot_router(integration_repository))
            app.include_router(create_channel_webhook_router(integration_repository))
            from .meta_messaging import MetaMessaging, create_meta_messaging_router
            app.include_router(create_meta_messaging_router(MetaMessaging(PostgresRepository(config.database_url), integration_repository)))  # Direct + Messenger
            app.include_router(create_competition_router(
                CompetitionRepository(PostgresRepository(config.database_url)),
            ))
        app.include_router(create_sales_router(SalesRepository(PostgresRepository(config.database_url))))
        app.include_router(create_results_router(ResultsRepository(PostgresRepository(config.database_url))))
        app.include_router(create_lead_company_router(LeadCompanyRepository(PostgresRepository(config.database_url))))
        app.include_router(create_workspace_router(PostgresWorkspaceResetRepository(PostgresRepository(config.database_url))))

    return app
