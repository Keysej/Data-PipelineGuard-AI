# Event transport between the simulator and the ingestion consumer.
#
# Two backends, selected by EVENT_BUS_BACKEND:
#   - "kafka" (default): real Kafka, matches the documented local dev stack
#     in docker-compose.yml.
#   - "memory": an in-process asyncio.Queue. Used for the lightweight cloud
#     demo deploy, where running Kafka+Zookeeper isn't worth the memory cost
#     for a single-process portfolio demo.
#
# Both expose the same publish()/consume() shape so pipeline_simulator.py and
# kafka_consumer.py don't need to know which backend is active.
import asyncio
import json
import os
from collections.abc import AsyncIterator

KAFKA_BOOTSTRAP_SERVERS = os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "")
KAFKA_TOPIC = os.environ.get("KAFKA_TOPIC", "pipeline-events")
EVENT_BUS_BACKEND = os.environ.get("EVENT_BUS_BACKEND", "kafka")


class KafkaEventBus:
    """Real Kafka transport - the documented local dev / production-parity path."""

    def __init__(self) -> None:
        self._producer = None

    async def publish(self, key: str, event: dict) -> None:
        if self._producer is None:
            from aiokafka import AIOKafkaProducer

            self._producer = AIOKafkaProducer(
                bootstrap_servers=KAFKA_BOOTSTRAP_SERVERS,
                value_serializer=lambda v: json.dumps(v).encode("utf-8"),
                key_serializer=lambda k: k.encode("utf-8"),
            )
            await self._producer.start()
        await self._producer.send_and_wait(KAFKA_TOPIC, key=key, value=event)

    async def consume(self) -> AsyncIterator[dict]:
        from aiokafka import AIOKafkaConsumer

        consumer = AIOKafkaConsumer(
            KAFKA_TOPIC,
            bootstrap_servers=KAFKA_BOOTSTRAP_SERVERS,
            group_id="pipelineguard-ingestion",
            value_deserializer=lambda v: json.loads(v.decode("utf-8")),
            key_deserializer=lambda k: k.decode("utf-8") if k is not None else None,
            auto_offset_reset="earliest",
        )
        await consumer.start()
        try:
            async for message in consumer:
                yield message.value
        finally:
            await consumer.stop()

    async def close(self) -> None:
        if self._producer is not None:
            await self._producer.stop()


class MemoryEventBus:
    """In-process asyncio.Queue transport for the lightweight cloud demo -
    same shape as Kafka, no broker required. Only works within a single
    process, which is exactly the deploy target it's for."""

    def __init__(self) -> None:
        self._queue: asyncio.Queue[dict] = asyncio.Queue()

    async def publish(self, key: str, event: dict) -> None:
        await self._queue.put(event)

    async def consume(self) -> AsyncIterator[dict]:
        while True:
            yield await self._queue.get()

    async def close(self) -> None:
        pass


# Module-level singleton: the simulator (publisher) and consumer must share
# the same MemoryEventBus instance when that backend is active, since it's
# just an in-process queue with no external broker to rendezvous through.
_event_bus: KafkaEventBus | MemoryEventBus | None = None


def get_event_bus() -> KafkaEventBus | MemoryEventBus:
    global _event_bus
    if _event_bus is None:
        _event_bus = MemoryEventBus() if EVENT_BUS_BACKEND == "memory" else KafkaEventBus()
    return _event_bus
