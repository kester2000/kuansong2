import argparse
import asyncio
import fcntl
import logging
import os
from runtime.config import field_options
from pathlib import Path

from field.drivers.snowluma import connection
from field.record import Journal
from field.history import catch_up
from field.session import Session
from runtime.alert import alert


async def serve(config):
    os.umask(0o077)
    root = Path(config["data"]) / "recordings" / str(int(config["account"]))
    root.mkdir(parents=True,exist_ok=True)
    with (root / "account.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX | fcntl.LOCK_NB)
        journal = Journal(root / "matches.sqlite3")
        session = Session(config,journal)
        try:
            while True:
                try:
                    async with connection(config["url"],config.get("token","")) as driver:
                        identity = await driver.call("get_login_info",{})
                        if str(identity.get("user_id")) != config["account"]:
                            raise ValueError("SnowLuma login does not match configured account")
                        logging.info("SnowLuma connected, OneBot account verified")
                        if session.origin:
                            await catch_up(driver,config,session)
                            if journal.flag("paused"):
                                alert(journal.flag("paused"),config.get("webhook"))
                        while True:
                            await session.ingest(await driver.receive(),driver)
                except (OSError, RuntimeError, TimeoutError, ValueError) as error:
                    alert(f"实战连接或策略异常 {type(error).__name__}",config.get("webhook"))
                    await asyncio.sleep(3)
        finally:
            session.close()
            journal.db.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser()
    parser.add_argument("--config",type=Path,required=True)
    asyncio.run(serve(field_options(parser.parse_args().config)))
