from faststream.rabbit import ExchangeType, RabbitExchange, RabbitQueue

PAYMENTS_EXCHANGE = "payments"
PAYMENTS_NEW = "payments.new"
DLX_EXCHANGE = "payments.dlx"
DEAD_QUEUE = "payments.dead"

payments_exchange = RabbitExchange(
    PAYMENTS_EXCHANGE,
    type=ExchangeType.DIRECT,
    durable=True,
)

payments_new_queue = RabbitQueue(
    PAYMENTS_NEW,
    durable=True,
    arguments={
        "x-dead-letter-exchange": DLX_EXCHANGE,
        "x-dead-letter-routing-key": DEAD_QUEUE,
    },
)

dlx_exchange = RabbitExchange(
    DLX_EXCHANGE,
    type=ExchangeType.DIRECT,
    durable=True,
)

dead_queue = RabbitQueue(DEAD_QUEUE, durable=True)
