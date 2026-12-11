"""Manage providers through the local Ginus HTTP API."""

import argparse
import json
import os
import sys
from urllib.parse import quote

import httpx


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-url", default="http://127.0.0.1:8765")
    parser.add_argument("--origin", default="http://127.0.0.1:1420")
    commands = parser.add_subparsers(dest="command", required=True)

    create = commands.add_parser("create", help="Create a provider")
    create.add_argument("--name", required=True)
    create.add_argument("--base-url", required=True, help="Model provider URL")
    create.add_argument(
        "--models",
        type=json.loads,
        help='JSON model list, e.g. [{"name":"gpt-4.1","enabled":true}]',
    )
    create.add_argument(
        "--enabled", action=argparse.BooleanOptionalAction, default=None
    )
    create.add_argument("--api-key", help="Provider API key")

    commands.add_parser("list", help="List providers")
    get = commands.add_parser("get", help="Get a provider")
    get.add_argument("provider_name")

    update = commands.add_parser("update", help="Update a provider")
    update.add_argument("provider_name")
    update.add_argument("--name")
    update.add_argument("--base-url", help="Model provider URL")
    update.add_argument(
        "--models",
        type=json.loads,
        help="Replace the model list with a JSON array; [] clears the list",
    )
    update.add_argument(
        "--enabled", action=argparse.BooleanOptionalAction, default=None
    )
    update.add_argument("--api-key", help="Provider API key")

    delete = commands.add_parser("delete", help="Delete a provider")
    delete.add_argument("provider_name")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    token = os.environ.get("GINUS_API_TOKEN")
    if not token:
        print("Set GINUS_API_TOKEN to the server's token.", file=sys.stderr)
        return 2

    payload = {}
    if args.command in ("create", "update"):
        for field in ("name", "base_url", "models", "enabled", "api_key"):
            value = getattr(args, field)
            if value is not None:
                payload[field] = value
        if not payload:
            print("Specify at least one field to update.", file=sys.stderr)
            return 2

    methods = {
        "create": "POST",
        "list": "GET",
        "get": "GET",
        "update": "PATCH",
        "delete": "DELETE",
    }
    path = "/v1/providers"
    if args.command in ("get", "update", "delete"):
        path += "/" + quote(args.provider_name, safe="")

    try:
        with httpx.Client(
            base_url=args.api_url,
            headers={"Authorization": f"Bearer {token}", "Origin": args.origin},
            timeout=10.0,
            trust_env=False,
        ) as client:
            response = client.request(methods[args.command], path, json=payload or None)
            response.raise_for_status()
    except httpx.HTTPStatusError as error:
        print(f"API request failed: HTTP {error.response.status_code}", file=sys.stderr)
        try:
            detail = error.response.json().get("detail")
            if isinstance(detail, str):
                print(detail, file=sys.stderr)
        except (ValueError, AttributeError):
            pass
        return 1
    except httpx.RequestError as error:
        print(f"API request failed: {type(error).__name__}", file=sys.stderr)
        return 1

    if response.status_code == 204:
        print("Provider deleted.")
    else:
        print(json.dumps(response.json(), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
