
from app.api.auth import router as auth_router
from app.api.zones import router as zones_router
from app.api.controllers import router as controllers_router
from app.api.luminaires import router as luminaires_router
from app.api.sensors import router as sensors_router
from app.api.telemetry import router as telemetry_router
from app.api.sensor_events import router as sensor_events_router
from app.api.dimming_scenarios import router as dimming_scenarios_router
from app.api.brightness_commands import router as brightness_commands_router
from app.api.thresholds import router as thresholds_router
from app.api.incidents import router as incidents_router
from app.api.work_orders import router as work_orders_router
from app.api.notifications import router as notifications_router
from app.api.audit_logs import router as audit_logs_router
from app.api.reports import router as reports_router
from app.api.energy_savings import router as energy_savings_router
from app.api.health import router as health_router


def include_routers(app):
    app.include_router(health_router)
    app.include_router(auth_router, prefix="/api/v1")
    app.include_router(zones_router, prefix="/api/v1")
    app.include_router(controllers_router, prefix="/api/v1")
    app.include_router(luminaires_router, prefix="/api/v1")
    app.include_router(sensors_router, prefix="/api/v1")
    app.include_router(telemetry_router, prefix="/api/v1")
    app.include_router(sensor_events_router, prefix="/api/v1")
    app.include_router(dimming_scenarios_router, prefix="/api/v1")
    app.include_router(brightness_commands_router, prefix="/api/v1")
    app.include_router(thresholds_router, prefix="/api/v1")
    app.include_router(incidents_router, prefix="/api/v1")
    app.include_router(work_orders_router, prefix="/api/v1")
    app.include_router(notifications_router, prefix="/api/v1")
    app.include_router(audit_logs_router, prefix="/api/v1")
    app.include_router(reports_router, prefix="/api/v1")
    app.include_router(energy_savings_router, prefix="/api/v1")