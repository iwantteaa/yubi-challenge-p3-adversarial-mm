import random

from mm.book import BUY, SELL, OrderBook


def test_price_time_priority():
    b = OrderBook()
    b.limit("a", SELL, 101, 5)
    b.limit("b", SELL, 101, 5)
    b.limit("c", SELL, 100, 5)
    fills = b.market("t", BUY, 8)
    assert [(f.maker, f.price, f.qty) for f in fills] == [("c", 100, 5), ("a", 101, 3)]
    assert b.depth(SELL) == [(101, 7)]


def test_marketable_limit_matches_then_rests():
    b = OrderBook()
    b.limit("m", SELL, 100, 3)
    oid, fills = b.limit("t", BUY, 101, 5)
    assert sum(f.qty for f in fills) == 3 and fills[0].price == 100
    assert oid is not None and b.best_bid == 101 and b.best_ask is None


def test_cancel_removes_level():
    b = OrderBook()
    oid, _ = b.limit("a", BUY, 99, 4)
    assert b.best_bid == 99
    assert b.cancel(oid)
    assert b.best_bid is None and not b.cancel(oid)
    b.check_integrity()


def test_self_trade_prevention_cancels_resting():
    b = OrderBook()
    b.limit("a", SELL, 100, 5)
    b.limit("x", SELL, 101, 5)
    fills = b.market("a", BUY, 3)
    assert all(f.maker != "a" for f in fills)
    assert fills[0].maker == "x" and fills[0].price == 101
    b.check_integrity()


def test_random_operations_keep_book_consistent():
    rng = random.Random(3)
    b = OrderBook()
    ids = []
    for _ in range(3000):
        r = rng.random()
        if r < 0.5:
            oid, _ = b.limit(rng.choice("abc"), rng.choice((BUY, SELL)), rng.randint(95, 105), rng.randint(1, 9))
            if oid:
                ids.append(oid)
        elif r < 0.8 and ids:
            b.cancel(ids.pop(rng.randrange(len(ids))))
        else:
            b.market(rng.choice("abc"), rng.choice((BUY, SELL)), rng.randint(1, 15))
        b.check_integrity()
