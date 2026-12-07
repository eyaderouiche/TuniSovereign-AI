"""Local gRPC ingestion of simulated municipal telemetry, protected by JWT."""

import argparse
from concurrent import futures
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
import logging
import math
import os
from pathlib import Path
import sys
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "protos"))
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django
django.setup()

import grpc
import baladiya_pb2 as pb
import baladiya_pb2_grpc as rpc
from django.db import DatabaseError, close_old_connections
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError

from tunisovereign_core.models import (
    Milestone, MunicipalTelemetryReading, StakeholderUser,
)

LOGGER = logging.getLogger("baladiya.grpc")
SCENARIOS = {"NORMAL", "PROGRESS_LAG", "LOCATION_OUTLIER"}


def authenticate(context):
    headers = [value for key, value in context.invocation_metadata() if key == "authorization"]
    parts = headers[0].split() if len(headers) == 1 else []
    if len(parts) != 2 or parts[0].lower() != "bearer":
        context.abort(grpc.StatusCode.UNAUTHENTICATED, "JWT Bearer requis.")
    try:
        authentication = JWTAuthentication()
        token = authentication.get_validated_token(parts[1])
        user = authentication.get_user(token)
    except (AuthenticationFailed, InvalidToken, TokenError):
        context.abort(grpc.StatusCode.UNAUTHENTICATED, "JWT invalide ou expire.")
    if user.role != StakeholderUser.Role.AGENT_SERVICE or user.municipality_id is None:
        context.abort(grpc.StatusCode.PERMISSION_DENIED, "Compte AGENT_SERVICE avec municipalite requis.")
    return user, token


def normalized_reading(message, user, context):
    try:
        event_id = UUID(message.event_id)
        observed_at = datetime.fromisoformat(message.observed_at.replace("Z", "+00:00"))
        if observed_at.tzinfo is None or observed_at.utcoffset() is None:
            raise ValueError("Date sans fuseau horaire")
        observed_at = observed_at.astimezone(timezone.utc)
        if observed_at > datetime.now(timezone.utc) + timedelta(minutes=5):
            raise ValueError("Date future")
    except (ValueError, TypeError, OverflowError):
        context.abort(grpc.StatusCode.INVALID_ARGUMENT, "UUID ou date ISO 8601 avec fuseau invalide.")

    fields = [
        (message.observed_progress, 0, 100),
        (message.simulated_disbursed_percent, 0, 100),
        (message.latitude, -90, 90),
        (message.longitude, -180, 180),
    ]
    if any(not math.isfinite(value) or not low <= value <= high for value, low, high in fields):
        context.abort(grpc.StatusCode.INVALID_ARGUMENT, "Pourcentage ou coordonnees invalides.")
    if message.scenario not in SCENARIOS:
        context.abort(grpc.StatusCode.INVALID_ARGUMENT, "Scenario inconnu.")
    if message.milestone_id < 1 or not Milestone.objects.filter(
        pk=message.milestone_id,
        project__proposal__municipality_id=user.municipality_id,
    ).exists():
        context.abort(grpc.StatusCode.PERMISSION_DENIED, "Jalon inexistant ou hors municipalite.")

    def decimal(value, places):
        return Decimal(str(value)).quantize(Decimal(places), rounding=ROUND_HALF_UP)

    values = {
        "milestone_id": message.milestone_id,
        "reported_by_id": user.pk,
        "observed_at": observed_at,
        "observed_progress": decimal(message.observed_progress, "0.01"),
        "simulated_disbursed_percent": decimal(message.simulated_disbursed_percent, "0.01"),
        "latitude": decimal(message.latitude, "0.000001"),
        "longitude": decimal(message.longitude, "0.000001"),
        "ground_truth_anomaly": message.ground_truth_anomaly,
        "scenario": message.scenario,
        "source": "SIMULATOR",
    }
    canonical = json.dumps(
        {"event_id": str(event_id), **values},
        default=str, sort_keys=True, separators=(",", ":"),
    )
    values["payload_sha256"] = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return event_id, values


class BaladiyaTelemetryService(rpc.BaladiyaTelemetryServicer):
    def StreamReadings(self, request_iterator, context):
        close_old_connections()
        accepted = duplicates = 0
        try:
            user, token = authenticate(context)
            for index, message in enumerate(request_iterator, start=1):
                if index > 10000:
                    context.abort(grpc.StatusCode.RESOURCE_EXHAUSTED, "Maximum 10000 lectures par flux.")
                if not context.is_active():
                    break
                try:
                    token.check_exp()
                except TokenError:
                    context.abort(grpc.StatusCode.UNAUTHENTICATED, "JWT expire pendant le flux.")
                event_id, values = normalized_reading(message, user, context)
                reading, created = MunicipalTelemetryReading.objects.get_or_create(
                    event_id=event_id, defaults=values,
                )
                if created:
                    accepted += 1
                elif reading.payload_sha256 == values["payload_sha256"] and reading.reported_by_id == user.pk:
                    duplicates += 1
                else:
                    context.abort(grpc.StatusCode.ALREADY_EXISTS, "UUID deja utilise pour un autre releve.")
            LOGGER.info("Flux termine: accepted=%s duplicates=%s", accepted, duplicates)
            return pb.IngestionSummary(
                accepted=accepted, duplicates=duplicates,
                message="Lectures simulees enregistrees dans Django.",
            )
        except DatabaseError:
            LOGGER.exception("Erreur de base pendant l'ingestion")
            context.abort(grpc.StatusCode.INTERNAL, "Verifiez PostgreSQL et les migrations.")
        finally:
            close_old_connections()


def build_server(bind="127.0.0.1:50051"):
    server = grpc.server(
        futures.ThreadPoolExecutor(max_workers=8),
        options=[("grpc.max_receive_message_length", 64 * 1024)],
    )
    rpc.add_BaladiyaTelemetryServicer_to_server(BaladiyaTelemetryService(), server)
    port = server.add_insecure_port(bind)
    if not port:
        raise RuntimeError("Impossible d'ouvrir le port gRPC.")
    return server, port


def main():
    parser = argparse.ArgumentParser(description="Serveur gRPC local Baladiya")
    parser.add_argument("--bind", default="127.0.0.1:50051")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    server, _ = build_server(args.bind)
    server.start()
    print(f"Serveur gRPC pret sur {args.bind} - Ctrl+C pour arreter", flush=True)
    try:
        server.wait_for_termination()
    except KeyboardInterrupt:
        server.stop(grace=2).wait()


if __name__ == "__main__":
    main()
