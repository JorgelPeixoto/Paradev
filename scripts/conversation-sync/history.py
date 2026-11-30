"""Read-only conversation normalization and deterministic merge for pinned chats."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from compression import zstd


def timestamp(value):
    if isinstance(value, (float, int)):
        return int(value if value > 10**11 else value * 1000)
    if isinstance(value, str):
        try:
            return int(datetime.fromisoformat(value.replace('Z', '+00:00')).timestamp() * 1000)
        except ValueError:
            pass
    return 0


def record(origin, identity, role, text, at, source_id=None, attachments=None, sequence=0):
    identity_key = source_id or hashlib.sha256(f'{at}:{role}:{text}'.encode()).hexdigest()
    return dict(id=f'{origin}:{identity}:{identity_key}', origin=origin, session=identity,
                role=role, text=text, at=timestamp(at), attachments=attachments or [], sequence=sequence)


def read_codex(path, identity, skip_imports=False):
    imported = False
    with (zstd.open(path, 'rt') if str(path).endswith('.zst') else Path(path).open()) as source:
        for index, line in enumerate(source):
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            item = row.get('payload', {})
            if row.get('type') == 'event_msg' and item.get('type') == 'task_started':
                imported = str(item.get('turn_id','')).startswith('external-import-')
            if skip_imports and imported:
                continue
            if row.get('type') != 'response_item' or item.get('type') != 'message':
                continue
            role = item.get('role')
            if role not in ('user', 'assistant') or item.get('channel') == 'analysis' or item.get('phase') == 'analysis':
                continue
            metadata = item.get('internal_chat_message_metadata_passthrough') or {}
            kinds = metadata.get('content_item_kinds') or []
            parts, attachments = [], []
            for n, part in enumerate(item.get('content') or []):
                kind = kinds[n] if n < len(kinds) else ''
                if role == 'user' and kinds and not kind.startswith('user.'):
                    continue
                if part.get('type') in ('input_text', 'output_text', 'text'):
                    text = part.get('text', '')
                    if role == 'user' and not kinds and text.lstrip().startswith(('<superset-context>', '<environment_context>', '<external_codex_apps_', '# AGENTS.md instructions', '<skill>')):
                        continue
                    parts.append(text)
                elif part.get('type') in ('input_image', 'image'):
                    attachments.append({'type': part['type'], 'status': 'preserved_in_original'})
            text = '\n'.join(parts)
            if not text.strip() and not attachments:
                continue
            at = metadata.get('create_time') or row.get('timestamp')
            yield record('codex', identity, role, text, at, item.get('id') or f'row-{index}', attachments, index)


def read_claude(path, identity, skip_imports=False):
    with (zstd.open(path, 'rt') if str(path).endswith('.zst') else Path(path).open()) as source:
        for index, line in enumerate(source):
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                continue
            if skip_imports and item.get('peixotoSync'):
                continue
            if item.get('type') not in ('user', 'assistant') or item.get('isMeta') or item.get('isSidechain'):
                continue
            message = item.get('message') or {}
            role = message.get('role')
            if role not in ('user', 'assistant'):
                continue
            content = message.get('content') or []
            if isinstance(content, str):
                content = [{'type': 'text', 'text': content}]
            parts, attachments = [], []
            for part in content:
                if part.get('type') == 'text':
                    text = part.get('text', '')
                    if role == 'user' and text.lstrip().startswith(('<superset-context>', '<task-notification>', '<system-reminder>')):
                        continue
                    parts.append(text)
                elif part.get('type') in ('image', 'document'):
                    attachments.append({'type': part['type'], 'status': 'preserved_in_original'})
            text = '\n'.join(parts)
            if text.strip() or attachments:
                yield record('claude', identity, role, text, item.get('timestamp'), item.get('uuid') or f'row-{index}', attachments, index)


def merge(messages):
    """Only source identities are deduplicated; equal text alone is not proof."""
    unique = {}
    for message in messages:
        old = unique.get(message['id'])
        if old and old != message:
            raise ValueError(f"Source identity changed: {message['id']}")
        unique[message['id']] = message
    return sorted(unique.values(), key=lambda item: (item['at'], item['origin'], item['session'], item.get('sequence', 0), item['id']))


def write_archive(path, messages, sources):
    """Staging archive only. Never writes a vendor history or starts an agent."""
    path = Path(path)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    data = {'schemaVersion': 1, 'status': 'staging-not-published', 'sources': sources,
            'messages': merge(messages), 'limitations': ['Native images and tool executions remain in their originals; no claim of complete native equivalence.']}
    temporary = path.with_suffix('.tmp')
    with temporary.open('w', encoding='utf8') as out:
        temporary.chmod(0o600)
        json.dump(data, out, ensure_ascii=False, indent=2)
    temporary.replace(path)
    return data
