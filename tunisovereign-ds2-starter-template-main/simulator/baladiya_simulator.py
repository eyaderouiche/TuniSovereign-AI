"""Seeded synthetic readings -> authenticated client-streaming gRPC -> Django."""

import argparse
from datetime import datetime, timedelta, timezone
import getpass
import json
from pathlib import Path
import random
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "protos"))

import grpc
import baladiya_pb2 as pb
import baladiya_pb2_grpc as rpc


def generate_readings(count=300, milestone_id=1, seed=42):
    if not 2 <= count <= 10000 or milestone_id < 1:
        raise ValueError("Choisissez 2 a 10000 lectures et un jalon positif.")
    rng = random.Random(seed)
    start = datetime.now(timezone.utc) - timedelta(minutes=5 * (count - 1))
    rows = []
    for index in range(count):
        progress = max(0, min(100, 10 + 60 * index / (count - 1) + rng.gauss(0, 1.2)))
        paid = max(0, min(100, progress + rng.gauss(0, 2)))
        latitude = 35.237 + rng.gauss(0, 0.0005)
        longitude = 9.120 + rng.gauss(0, 0.0005)
        draw = rng.random()
        scenario = "NORMAL"
        if draw < 0.10:
            scenario = "PROGRESS_LAG"
            paid = min(100, progress + rng.uniform(30, 38))
        elif draw < 0.20:
            scenario = "LOCATION_OUTLIER"
            latitude = 36.800 + rng.gauss(0, 0.001)
            longitude = 10.180 + rng.gauss(0, 0.001)
        rows.append({
            "event_id": str(uuid4()),
            "milestone_id": milestone_id,
            "observed_at": (start + timedelta(minutes=5 * index)).isoformat(),
            "observed_progress": round(progress, 2),
            "simulated_disbursed_percent": round(paid, 2),
            "latitude": round(latitude, 6),
            "longitude": round(longitude, 6),
            "ground_truth_anomaly": scenario != "NORMAL",
            "scenario": scenario,
        })
    return rows


def load_or_create_dataset(path, count, milestone_id, seed):
    path = Path(path)
    if path.exists():
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        if not rows or any(row["milestone_id"] != milestone_id for row in rows):
            raise ValueError("Le fichier existant est vide ou concerne un autre jalon.")
        print(f"Jeu existant reutilise : {len(rows)} lectures.")
        return rows
    rows = generate_readings(count, milestone_id, seed)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf-8",
    )
    temporary.replace(path)
    print(f"Jeu cree : {path}")
    return rows


def fetch_token(http_base, username, password):
    body = json.dumps({"username": username, "password": password}).encode("utf-8")
    request = Request(
        http_base.rstrip("/") + "/api/auth/login/",
        data=body, headers={"Content-Type": "application/json"}, method="POST",
    )
    with urlopen(request, timeout=15) as response:
        result = json.load(response)
    return result["access"]


def send_readings(rows, token, target="127.0.0.1:50051", interval=0.01, timeout=60):
    def messages():
        for row in rows:
            yield pb.MunicipalReading(**row)
            if interval:
                time.sleep(interval)

    with grpc.insecure_channel(target) as channel:
        grpc.channel_ready_future(channel).result(timeout=10)
        return rpc.BaladiyaTelemetryStub(channel).StreamReadings(
            messages(), metadata=[("authorization", "Bearer " + token)], timeout=timeout,
        )


def main():
    parser = argparse.ArgumentParser(description="Simulateur municipal Baladiya")
    parser.add_argument("--http-base", default="http://127.0.0.1:8010")
    parser.add_argument("--grpc-target", default="127.0.0.1:50051")
    parser.add_argument("--username", default="agent_demo")
    parser.add_argument("--milestone", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--interval", type=float, default=0.01)
    parser.add_argument("--dataset", type=Path, default=ROOT / "simulator" / "baladiya_dataset.jsonl")
    args = parser.parse_args()
    if not 0 <= args.interval <= 1:
        parser.error("interval doit etre compris entre 0 et 1 seconde.")
    try:
        rows = load_or_create_dataset(args.dataset, args.count, args.milestone, args.seed)
        anomalies = sum(row["ground_truth_anomaly"] for row in rows)
        print(f"Lectures : {len(rows)} ; anomalies injectees : {anomalies}.")
        password = getpass.getpass(f"Mot de passe de {args.username} : ")
        token = fetch_token(args.http_base, args.username, password)
        print("Connexion reussie. Envoi du flux gRPC...", flush=True)
        result = send_readings(rows, token, args.grpc_target, args.interval)
        print(f"Acceptees : {result.accepted}")
        print(f"Doublons ignores : {result.duplicates}")
        print(result.message)
    except HTTPError as error:
        print(f"Erreur HTTP {error.code} : {error.read().decode('utf-8', errors='replace')}", file=sys.stderr)
        return 1
    except grpc.RpcError as error:
        print(f"Erreur gRPC {error.code().name} : {error.details()}", file=sys.stderr)
        return 1
    except (URLError, grpc.FutureTimeoutError, OSError, ValueError, KeyError) as error:
        print(f"Erreur : {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
