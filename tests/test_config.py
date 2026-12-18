from app.core.config import resolve_service_urls

def test_compose_service_names_are_routed_to_loopback_ports():
    database,redis=resolve_service_urls("postgresql+asyncpg://vpnstor:secret@db:5432/vpnstor","redis://redis:6379/0",23456,34567)
    assert database=="postgresql+asyncpg://vpnstor:secret@127.0.0.1:23456/vpnstor"
    assert redis=="redis://127.0.0.1:34567/0"

def test_external_database_urls_are_not_rewritten():
    database,redis=resolve_service_urls("postgresql+asyncpg://u:p@external.example:5432/db","redis://localhost:6379/0",23456,34567)
    assert database.endswith("@external.example:5432/db")
    assert redis=="redis://localhost:6379/0"
