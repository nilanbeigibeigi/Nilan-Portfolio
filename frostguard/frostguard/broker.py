"""A local MQTT broker in pure Python (amqtt), for laptops without Mosquitto:  python -m frostguard.broker"""
import asyncio
import sys


async def main(port):
    from amqtt.broker import Broker
    b = Broker({"listeners": {"default": {"type": "tcp", "bind": f"0.0.0.0:{port}"}}})
    await b.start()
    print(f"MQTT broker on :{port}", flush=True)
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(main(int(sys.argv[1]) if len(sys.argv) > 1 else 1883))
