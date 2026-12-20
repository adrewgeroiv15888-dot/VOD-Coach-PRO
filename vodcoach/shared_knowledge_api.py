
def register_routes(app, service):
    """Attach the shared corpus API to the local-only desktop server."""
    from fastapi import HTTPException

    @app.get("/api/shared-knowledge")
    def shared_status():
        return service.status()

    @app.post("/api/shared-knowledge/import")
    def shared_import(payload: dict):
        try:
            return service.import_corpus(payload.get("corpus", payload))
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    @app.post("/api/shared-knowledge/sync")
    def shared_sync(payload: dict):
        try:
            from .shared_knowledge import DEFAULT_CORPUS_URL
            return service.sync_from_url(payload.get("url") or DEFAULT_CORPUS_URL)
        except (ValueError, OSError) as exc:
            raise HTTPException(502, str(exc))

    @app.post("/api/shared-knowledge/similar")
    def shared_similar(payload: dict):
        return service.search(payload.get("context") or {}, payload.get("limit", 5))

    @app.post("/api/shared-knowledge/contribute")
    def shared_contribute(payload: dict):
        try:
            return service.contribute(payload.get("match_id", ""),
                payload.get("episodes") or [], payload.get("consent") is True)
        except ValueError as exc:
            raise HTTPException(400, str(exc))
