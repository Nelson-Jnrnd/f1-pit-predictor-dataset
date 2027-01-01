"""python -m livetiming {serve,simulate,replay,export}: see README.md"""
import argparse, asyncio, json, logging, os
from pathlib import Path
from aiohttp import web
from . import feed, sources


MODELS = str(Path(__file__).parent / "model")


async def run(*apps):
    """Serve several (app, host, port) at once, until Ctrl-C."""
    runners = []
    try:
        for app, host, port in apps:
            runner = web.AppRunner(app, access_log=None, shutdown_timeout=1)
            await runner.setup()
            runners.append(runner)
            await web.TCPSite(runner, host, port).start()
            print(f"http://{host}:{port}", flush=True)
        await asyncio.Event().wait()
    finally:
        for runner in reversed(runners):
            await runner.cleanup()


def main():
    p = argparse.ArgumentParser(prog="livetiming")
    sub = p.add_subparsers(dest="do", required=True)
    s = {n: sub.add_parser(n, help=h) for n, h in dict(
        serve="follow the live feed", simulate="send a past race like the F1 server does",
        replay="simulate and serve together, to use the tool on a past race", export="write a replay page that needs no server").items()}
    for n in ("simulate", "replay", "export"):
        s[n].add_argument("race", help="folder of .jsonStream files, recording, or OpenF1 session key")
    for n in ("simulate", "replay"):
        s[n].add_argument("--speed", type=float, default=1., help="1 is the real rhythm")
        s[n].add_argument("--lap", type=int, help="start at this lap")
        s[n].add_argument("--cut-every", type=float, help="cut the connection every N seconds, to test")
        s[n].add_argument("--feed-port", type=int, default=8001)
    for n in ("serve", "replay"):
        s[n].add_argument("--port", type=int, default=int(os.environ.get("PORT", 8000)))
        s[n].add_argument("--host", default="127.0.0.1", help="0.0.0.0 to open the page from a phone on the same network")
        s[n].add_argument("--record", help="folder for the recordings; a restarted server reads them back")
        s[n].add_argument("--password", default=os.environ.get("LIVETIMING_PASSWORD"), help="asked once on each phone; better given by LIVETIMING_PASSWORD")
        s[n].add_argument("--public", action="store_true", help="refuse to start without a password")
    for n in ("serve", "replay", "export"):
        s[n].add_argument("--models", default=MODELS, help="folder made by livetiming.prepare; an empty text shows no chances")
    s["serve"].add_argument("--feed", default=feed.OFFICIAL)
    s["export"].add_argument("out")
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    forecaster = None
    if getattr(a, "public", False) and not a.password:
        raise SystemExit("set LIVETIMING_PASSWORD: this server would be open to everyone")
    if getattr(a, "models", None):
        try:
            from .forecast import Forecaster
            forecaster = Forecaster(a.models)
        except ModuleNotFoundError as e:
            logging.warning("no stop chances: %s. Install livetiming/requirements-models.txt to show them.", e)
    if a.do == "export":
        from .export import export
        return export(sources.load(a.race), forecaster, a.out)
    from .server import Live
    from .simulator import Simulator
    apps = []
    if a.do in ("simulate", "replay"):
        apps.append((Simulator(sources.load(a.race), a.speed, a.lap, a.cut_every).app(), "127.0.0.1", a.feed_port))
    if a.do in ("serve", "replay"):
        url = a.feed if a.do == "serve" else f"http://127.0.0.1:{a.feed_port}/signalrcore"
        apps.append((Live(url, a.record, forecaster, replay=a.do == "replay", password=a.password).app(), a.host, a.port))
    try:
        asyncio.run(run(*apps))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
