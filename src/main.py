"""Boot everything in one process: `uv run python -m src.main`.
Order matters for reboot recovery: the factory re-creates every stored agent first, then subscribers
register, then bus.start() resets in_flight to pending and delivery resumes."""
import asyncio
import uvicorn
from src import config
from src.bus.bus import make_bus
from src.factory.factory import Factory
from src.orchestrator.delivery import Delivery
from src.orchestrator.router import Router
from src.store import db
from src.ui.app import consume_results, create_app
async def main() -> None:
    conn = db.connect(config.DB_PATH)
    bus = make_bus()
    factory = Factory(bus, config.DB_PATH)
    await factory.start()  # restore_all, then subscribe factory.create
    Router(bus, conn).start()
    Delivery(bus, conn).start()
    consume_results(bus)  # results go back to the UI
    await bus.start()  # reset in_flight -> pending, subscribers resume
    server = uvicorn.Server(uvicorn.Config(create_app(bus, conn), port=config.UI_PORT, log_level="warning"))
    print(f"UI on http://127.0.0.1:{config.UI_PORT}")
    try:
        await server.serve()
    finally:
        await factory.close()
        await bus.close()
if __name__ == "__main__":
    asyncio.run(main())
