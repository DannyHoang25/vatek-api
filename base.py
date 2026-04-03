import json
import aio_pika


async def publish(exchange_name: str, queue_name: str, body: dict) -> None:
    connection = await aio_pika.connect_robust(
        "amqp://scenecontrolai:scenecontrolai@192.168.1.71:5672/"
    )
    async with connection:
        channel = await connection.channel()
        exchange = await channel.declare_exchange(
            exchange_name,
            aio_pika.ExchangeType.DIRECT,
            durable=True,
        )
        queue = await channel.declare_queue(queue_name, durable=True)
        await queue.bind(exchange, routing_key=queue_name)

        await exchange.publish(
            aio_pika.Message(
                body=json.dumps(body).encode(),
                delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
            ),
            routing_key=queue_name,
        )
