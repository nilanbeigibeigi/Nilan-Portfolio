"""Real-time pipeline: payments topic -> MuleWatch consumer -> decisions topic.

  producer : replays the simulated bank's payments into Kafka / Redpanda (topic "payments")
  consumer : for every payment, computes online features, scores it (ONNX Runtime if installed,
             else the pure-Python tree walker), picks Allow / Friction / Hold, attaches the top
             reasons, and publishes to topic "decisions". The graph job reruns every simulated night.

  python -m mulewatch.stream demo --broker memory          # everything in one process (tests, laptops)
  python -m mulewatch.stream producer --bootstrap localhost:9092
  python -m mulewatch.stream consumer --bootstrap localhost:9092
"""
from __future__ import annotations

import argparse
import json
import os
import queue
import statistics
import time

from .features import FEATURES, FeatureEngine
from .graph import NightlyGraph
from .policy import decide
from .tree_eval import TreeModel

HERE = os.path.dirname(os.path.abspath(__file__))
ART = os.path.join(HERE, "..", "artifacts")


# ---------- brokers ----------
class MemoryBroker:
    def __init__(self):
        self.topics = {}

    def send(self, topic, value):
        self.topics.setdefault(topic, queue.Queue()).put(value)

    def poll(self, topic, timeout=0.5):
        try:
            return self.topics.setdefault(topic, queue.Queue()).get(timeout=timeout)
        except queue.Empty:
            return None

    def flush(self):
        pass


class KafkaBroker:
    """Works with Apache Kafka and Redpanda (same wire protocol)."""

    def __init__(self, bootstrap, group="mulewatch", topics=("payments",)):
        from kafka import KafkaConsumer, KafkaProducer
        self.producer = KafkaProducer(bootstrap_servers=bootstrap, linger_ms=5, value_serializer=lambda v: json.dumps(v).encode())
        self.consumer = KafkaConsumer(*topics, bootstrap_servers=bootstrap, group_id=group, auto_offset_reset="earliest",
                                      enable_auto_commit=True, value_deserializer=lambda b: json.loads(b.decode()), consumer_timeout_ms=4000)
        self._it = iter(self.consumer)

    def send(self, topic, value):
        self.producer.send(topic, value)

    def poll(self, topic=None, timeout=None):
        try:
            return next(self._it).value
        except StopIteration:
            return None

    def flush(self):
        self.producer.flush()


# ---------- scoring ----------
class Scorer:
    def __init__(self, artifacts=ART, prefer_onnx=True):
        self.spec = json.load(open(os.path.join(artifacts, "model_spec.json")))
        self.tree = TreeModel(os.path.join(artifacts, "model.json"))
        self.sess = None
        if prefer_onnx:
            try:
                import numpy as np
                import onnxruntime as ort
                self.np = np
                self.sess = ort.InferenceSession(os.path.join(artifacts, "model.onnx"))
                self.out = self.sess.get_outputs()[1].name
            except Exception:
                self.sess = None
        self.engine_name = "onnxruntime" if self.sess else "pure-python"

    def score(self, x):
        if self.sess:
            return float(self.sess.run([self.out], {"features": self.np.asarray([x], dtype=self.np.float32)})[0][0, 1])
        return self.tree.predict(x)

    def reasons(self, x, k=3):
        c = self.tree.contributions(x)
        top = sorted(range(len(c)), key=lambda i: -c[i])[:k]
        return [self.spec["reasons"][FEATURES[i]] for i in top if c[i] > 0.05]


class Pipeline:
    def __init__(self, scorer: Scorer):
        self.scorer, self.eng, self.graph = scorer, FeatureEngine(), NightlyGraph()
        th = scorer.spec["thresholds"]
        self.tf, self.th = th["friction"], th["hold"]
        self.latencies = []

    def handle(self, e: dict) -> dict:
        t0 = time.perf_counter()
        if self.graph.maybe_run(e["ts"]):
            self.eng.graph_scores = self.graph.scores
        x = self.eng.process(e)
        self.graph.add(e)
        p = self.scorer.score(x)
        d = decide(p, self.tf, self.th)
        out = {"tx_id": e["tx_id"], "ts": e["ts"], "sender": e["sender"], "receiver": e["receiver"], "amount": e["amount"],
               "p_fraud": round(p, 5), "decision": d, "reasons": self.scorer.reasons(x) if d != "allow" else []}
        self.latencies.append((time.perf_counter() - t0) * 1000)
        return out

    def stats(self):
        L = sorted(self.latencies)
        if not L:
            return {}
        return {"scored": len(L), "p50_ms": round(statistics.median(L), 3), "p99_ms": round(L[int(0.99 * (len(L) - 1))], 3), "engine": self.scorer.engine_name}


def load_events(path, limit=None):
    import gzip
    if not os.path.exists(path) and os.path.exists(path + ".gz"):
        path += ".gz"
    with (gzip.open(path, "rt") if path.endswith(".gz") else open(path)) as f:
        for i, line in enumerate(f):
            if limit and i >= limit:
                break
            yield json.loads(line)


def run_producer(broker, events, rate=0):
    n = 0
    for e in events:
        broker.send("payments", e)
        n += 1
        if rate:
            time.sleep(1 / rate)
    broker.flush()
    return n


def run_consumer(broker, pipe, max_idle=2, expect=None):
    n, idle, counts = 0, 0, {"allow": 0, "friction": 0, "hold": 0}
    while True:
        e = broker.poll("payments", timeout=0.5)
        if e is None:
            idle += 1
            if idle >= max_idle or (expect and n >= expect):
                break
            continue
        idle = 0
        d = pipe.handle(e)
        counts[d["decision"]] += 1
        broker.send("decisions", d)
        n += 1
        if expect and n >= expect:
            break
    broker.flush()
    return n, counts


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("role", choices=["demo", "producer", "consumer"])
    ap.add_argument("--broker", choices=["memory", "kafka"], default="kafka")
    ap.add_argument("--bootstrap", default=os.environ.get("KAFKA_BOOTSTRAP", "localhost:9092"))
    ap.add_argument("--events", default=os.path.join(HERE, "..", "data", "events.jsonl"))
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--rate", type=float, default=0, help="events per second (0 = as fast as possible)")
    ap.add_argument("--no-onnx", action="store_true")
    a = ap.parse_args()
    if a.role == "demo":
        b = MemoryBroker()
        n = run_producer(b, load_events(a.events, a.limit))
        pipe = Pipeline(Scorer(prefer_onnx=not a.no_onnx))
        got, counts = run_consumer(b, pipe, expect=n)
        print(json.dumps({"produced": n, "consumed": got, "decisions": counts, **pipe.stats()}))
    elif a.role == "producer":
        b = KafkaBroker(a.bootstrap, group="mulewatch-producer", topics=())
        print("produced", run_producer(b, load_events(a.events, a.limit), a.rate))
    else:
        b = KafkaBroker(a.bootstrap)
        pipe = Pipeline(Scorer(prefer_onnx=not a.no_onnx))
        got, counts = run_consumer(b, pipe, max_idle=1)
        print(json.dumps({"consumed": got, "decisions": counts, **pipe.stats()}))


if __name__ == "__main__":
    main()
