#!/usr/bin/env python3
import argparse
import asyncio
import csv
import json
import os
import signal
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from telethon import TelegramClient, events
from telethon.errors import FloodWaitError
from telethon.tl.custom.message import Message

ENV_API_ID = "TG_API_ID"
ENV_API_HASH = "TG_API_HASH"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Fetch messages from a specific Telegram channel via Telethon."
    )
    parser.add_argument(
        "--channel",
        required=True,
        nargs="+",
        help="One or more channel usernames, invite links, or numeric peer IDs.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=100,
        help="Maximum number of messages to fetch. Default: 100.",
    )
    parser.add_argument(
        "--output",
        default="channel_messages.jsonl",
        help="Output file path. Default: channel_messages.jsonl.",
    )
    parser.add_argument(
        "--format",
        choices=("jsonl", "csv"),
        default="jsonl",
        help="Output format. Default: jsonl.",
    )
    parser.add_argument(
        "--session",
        default="telethon_session",
        help="Telethon session name or file path. Default: telethon_session.",
    )
    parser.add_argument(
        "--min-id",
        type=int,
        default=0,
        help="Only fetch messages with ID greater than this value.",
    )
    parser.add_argument(
        "--max-id",
        type=int,
        default=0,
        help="Only fetch messages with ID less than or equal to this value.",
    )
    parser.add_argument(
        "--reverse",
        action="store_true",
        help="Fetch from oldest to newest within the selected range.",
    )
    parser.add_argument(
        "--forward-to",
        help="Destination chat/channel username, invite link, or numeric peer ID.",
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="Listen for new messages and keep running.",
    )
    return parser.parse_args()


def get_credentials() -> tuple[int, str]:
    raw_api_id = os.getenv(ENV_API_ID)
    api_hash = os.getenv(ENV_API_HASH)

    if not raw_api_id or not api_hash:
        raise SystemExit(
            f"Missing Telegram API credentials. Set {ENV_API_ID} and {ENV_API_HASH}."
        )

    try:
        api_id = int(raw_api_id)
    except ValueError as exc:
        raise SystemExit(f"{ENV_API_ID} must be an integer.") from exc

    if not -(2**31) <= api_id <= (2**31 - 1):
        raise SystemExit(f"{ENV_API_ID} must fit in a signed 32-bit integer.")

    return api_id, api_hash


def serialize_message(message: Message) -> dict[str, Any]:
    return {
        "id": message.id,
        "date": message.date.astimezone(timezone.utc).isoformat() if message.date else None,
        "edit_date": (
            message.edit_date.astimezone(timezone.utc).isoformat()
            if message.edit_date
            else None
        ),
        "sender_id": message.sender_id,
        "chat_id": message.chat_id,
        "grouped_id": message.grouped_id,
        "post": message.post,
        "message": message.message,
        "views": message.views,
        "forwards": message.forwards,
        "replies": message.replies.replies if message.replies else None,
        "media": type(message.media).__name__ if message.media else None,
    }


def filter_message(message: Message, source_name: str) -> bool:
    # Fill in your own filtering logic here. Return True to forward the message.
    return True


def write_jsonl(output_path: Path, messages: list[dict[str, Any]]) -> None:
    with output_path.open("w", encoding="utf-8") as handle:
        for item in messages:
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")


def write_csv(output_path: Path, messages: list[dict[str, Any]]) -> None:
    fieldnames = [
        "id",
        "date",
        "edit_date",
        "sender_id",
        "chat_id",
        "grouped_id",
        "post",
        "message",
        "views",
        "forwards",
        "replies",
        "media",
    ]
    with output_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(messages)


async def fetch_messages(args: argparse.Namespace) -> None:
    if len(args.channel) != 1:
        raise SystemExit("Historical fetch mode accepts exactly one --channel value.")

    api_id, api_hash = get_credentials()
    output_path = Path(args.output).expanduser().resolve()
    source_ref = args.channel[0]

    async with TelegramClient(args.session, api_id, api_hash) as client:
        entity = await client.get_entity(source_ref)
        print(f"Resolved channel: {getattr(entity, 'title', None) or source_ref}")

        raw_messages: list[dict[str, Any]] = []
        try:
            async for message in client.iter_messages(
                entity,
                limit=args.limit,
                min_id=args.min_id,
                max_id=args.max_id,
                reverse=args.reverse,
            ):
                if not message:
                    continue
                raw_messages.append(serialize_message(message))
        except FloodWaitError as exc:
            raise SystemExit(f"Telegram rate limit hit. Retry after {exc.seconds} seconds.") from exc

    if args.format == "jsonl":
        write_jsonl(output_path, raw_messages)
    else:
        write_csv(output_path, raw_messages)

    print(f"Fetched {len(raw_messages)} messages to {output_path}")


async def forward_live_messages(args: argparse.Namespace) -> None:
    if not args.forward_to:
        raise SystemExit("--forward-to is required when using --live.")

    api_id, api_hash = get_credentials()
    stopped = asyncio.Event()

    async with TelegramClient(args.session, api_id, api_hash) as client:
        destination = await client.get_entity(args.forward_to)
        sources = [await client.get_entity(channel) for channel in args.channel]
        source_map = {
            getattr(source, "id", None): getattr(source, "title", None) or channel
            for source, channel in zip(sources, args.channel, strict=False)
        }

        print("Source channels:")
        for source in sources:
            print(f"- {getattr(source, 'title', None) or getattr(source, 'id', None)}")
        print(f"Forward destination: {getattr(destination, 'title', None) or args.forward_to}")

        @client.on(events.NewMessage(chats=sources))
        async def handler(event: events.NewMessage.Event) -> None:
            message = event.message
            if not message:
                return

            source_name = source_map.get(message.chat_id, str(message.chat_id))
            if not filter_message(message, source_name):
                print(f"Skipped message {message.id} from {source_name}")
                return

            try:
                await client.forward_messages(destination, message)
            except FloodWaitError as exc:
                print(
                    f"Rate limited while forwarding message {message.id}. "
                    f"Sleeping {exc.seconds} seconds."
                )
                await asyncio.sleep(exc.seconds)
                await client.forward_messages(destination, message)

            print(
                "Forwarded"
                f" message {message.id}"
                f" from {source_name}"
                f" to {getattr(destination, 'title', None) or args.forward_to}"
            )

        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                loop.add_signal_handler(sig, stopped.set)
            except NotImplementedError:
                pass

        print("Live forwarding started. Press Ctrl+C to stop.")
        await stopped.wait()
        print("Stopping live forwarding.")


def main() -> None:
    args = parse_args()
    started_at = datetime.now(timezone.utc)
    print(f"Started at {started_at.isoformat()}")
    if args.live:
        asyncio.run(forward_live_messages(args))
    else:
        asyncio.run(fetch_messages(args))


if __name__ == "__main__":
    main()
