#!/usr/bin/env python3
"""Bounded, data-only community intake. It never executes or extracts attachments."""
import argparse
import collections
from contextlib import suppress
import csv
from decimal import Decimal, ROUND_HALF_UP, localcontext
from fractions import Fraction
import hashlib
import importlib.util
import io
import json
import math
import os
from pathlib import Path
import re
import statistics
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib

REPOSITORY = 'GoblinFlash/Native-DX12-Linux'
ROOT = 'Benchmark Results/'
MAX_COMPRESSED = 8 * 1024 * 1024
MAX_EXPANDED = 16 * 1024 * 1024
MAX_MEMBER = 2 * 1024 * 1024
MAX_MEMBERS = 64
MAX_PROPOSAL = 512 * 1024
MAX_ISSUE = 64 * 1024
MAX_API = 2 * 1024 * 1024
MAX_PROCESSES = 512
TRANSIENT_ATTACHMENT = frozenset(('ATTACHMENT_UNAVAILABLE', 'ATTACHMENT_TIMEOUT'))
SUITES = ('compute', 'd4', 'k', 'kw')
SHARE_V2 = 'ndx12-share.v2'
SHARE_V3 = 'ndx12-share.v3'
V3_FRAME_SUITES = {
    'fwht': ('test4-fwht', '128x128', ('block',)),
    'sponza': ('test5-sponza', '64x64', ('scalar', 'tensor')),
    'bounce': ('test5-neural-grid', '1920x1080', ('constant', 'strong')),
}
V3_SUITES = SUITES + tuple(V3_FRAME_SUITES)
NATIVE_ONLY = ('sponza', 'bounce')
NATIVE_CODES = ('CONTROL_ARENA', 'SYSMEM_BUFFER', 'VRAM_BUFFER')
TELEMETRY_MODES = ('LIVE', 'OFF', 'DISABLED', 'NOT_RECORDED')
CHARTS = {
    'compute': ('chart.svg', 'Compute suite'),
    'd4': ('d4-chart.svg', 'Test 1 — D4'),
    'k': ('k-chart.svg', 'Test 2 — K'),
    'kw': ('kw-chart.svg', 'Test 3 — K WaveForm'),
    'fwht': ('fwht-chart.svg', 'Test 4 — FWHT'),
    'sponza': ('sponza-chart.svg', 'Test 5 — Sponza'),
    'bounce': ('bounce-chart.svg', 'Test 5 — Neural Grid'),
}
LEGACY_DRIVERS = ('615.78.08', '620.70.06')
# Share v3 releases take any NVIDIA driver version; the Issue and run.json must name the same one.
DRIVER_VERSION = r'[0-9]{3}\.[0-9]{2,3}(?:\.[0-9]{2})?'
RELEASE_VERSION = re.compile(r'v[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}')
# A Share v3 package records VERIFIED when run from its archive and INSTALLED when run as the installed benchmark.
INSTALL_STATES = ('VERIFIED', 'INSTALLED')
# Case and arm names that a later release adds to a known suite.
SCHEDULE_NAME = re.compile(r'[a-z0-9][a-z0-9_-]{0,47}')
STATUSES = ('VERIFIED', 'FAIL', 'HELD', 'NOT_RUN', 'UNKNOWN')
CLOCK_MODES = ('UNCHANGED', 'UNCHANGED_UNKNOWN', 'LOCKED', 'LOCK_REQUESTED', 'MANUAL', 'NOT_RECORDED')
V2_FILES = frozenset(('run.json', 'summary.txt', 'processes.csv', 'samples.csv',
    'compute-vulkan-samples.csv', 'test1-d4-processes.csv', 'test1-d4-vulkan-processes.csv',
    'test2-k-processes.csv', 'test2-k-vulkan-processes.csv', 'test3-kw-processes.csv',
    'test3-kw-vulkan-processes.csv', 'charts.html', 'charts/results.svg',
    'charts/d4-chart.svg', 'charts/k-chart.svg', 'charts/kw-chart.svg'))
FILES = V2_FILES | frozenset(
    [prefix + '-processes.csv' for prefix, _, _ in V3_FRAME_SUITES.values()] +
    ['test4-fwht-vulkan-processes.csv'] +
    ['charts/' + suite + '-chart.svg' for suite in V3_FRAME_SUITES])
GPU_NAMES = (
    'RTX 4090', 'RTX 4090 Laptop GPU', 'RTX 4090 D', 'RTX 4080', 'RTX 4080 Super',
    'RTX 4080 Laptop GPU', 'RTX 4070', 'RTX 4070 Ti', 'RTX 4070 Super',
    'RTX 4070 Ti Super', 'RTX 4070 Laptop GPU', 'RTX 4060', 'RTX 4060 Ti',
    'RTX 4060 Laptop GPU', 'RTX 4050 Laptop GPU', 'RTX 3090', 'RTX 3090 Ti',
    'RTX 3080', 'RTX 3080 Ti', 'RTX 3080 Laptop GPU', 'RTX 3080 Ti Laptop GPU',
    'RTX 3070', 'RTX 3070 Ti', 'RTX 3070 Laptop GPU', 'RTX 3070 Ti Laptop GPU',
    'RTX 3060', 'RTX 3060 Ti', 'RTX 3060 Laptop GPU', 'RTX 3050',
    'RTX 3050 Laptop GPU', 'RTX 3050 Ti Laptop GPU', 'RTX 3050 A Laptop GPU',
    'RTX 5090', 'RTX 5090 D', 'RTX 5090 Laptop GPU', 'RTX 5080', 'RTX 5080 Laptop GPU',
    'RTX 5070', 'RTX 5070 Ti', 'RTX 5070 Laptop GPU', 'RTX 5070 Ti Laptop GPU',
    'RTX 5060', 'RTX 5060 Ti', 'RTX 5060 Laptop GPU', 'RTX 5090 D v2', 'RTX 5050',
    'RTX 5050 Laptop GPU', 'RTX 2080 Ti', 'RTX 2080 Super', 'RTX 2080', 'RTX 2070 Super',
    'RTX 2070', 'RTX 2060 Super', 'RTX 2060', 'RTX 2050', 'RTX 3050 OEM',
    'RTX 3050 4GB Laptop GPU', 'RTX 3050 6GB Laptop GPU',
    # Memory-size variants: nvidia-smi gives the same name; the size comes from the Issue
    # form and is checked against the PCI ID where the PCI ID differs (RTX 3080).
    'RTX 3080 10GB', 'RTX 3080 12GB', 'RTX 3060 8GB', 'RTX 3060 12GB',
    'RTX 4060 Ti 8GB', 'RTX 4060 Ti 16GB', 'RTX 5060 Ti 8GB', 'RTX 5060 Ti 16GB',
    'RTX 2060 6GB', 'RTX 2060 12GB', 'RTX 3050 6GB', 'RTX 3050 8GB')
GPUS = {'NVIDIA/' + name.replace(' ', '_'): name for name in GPU_NAMES}
GPUS.update({'AMD/RX_7900_XTX': 'RX 7900 XTX', 'Intel/Arc_A770': 'Arc A770'})
MEMORY_TOKEN = re.compile(r' (4|6|8|10|11|12|16|20|24|32) ?gb(?= |$)')
# Memory-size category -> the category of the same name without the size.
MEMORY_VARIANTS = {key: base for key, name in GPUS.items() if MEMORY_TOKEN.search(name.casefold())
                   for base, other in GPUS.items()
                   if other.casefold() == MEMORY_TOKEN.sub('', name.casefold(), count=1)}
LEGACY = {2: ('NVIDIA/RTX_4060_Laptop_GPU', 'v0.1.4'),
          3: ('NVIDIA/RTX_3060_Ti', 'v0.1.4'),
          4: ('NVIDIA/RTX_3060', 'v0.1.4'), 5: ('NVIDIA/RTX_3090', 'v0.1.4')}
CATALOG_PATH = Path(__file__).with_name('community_releases.json')
# A numeric filename prefix is a bounded hint only, never GPU identity or a path.
# The benchmark names its archive share-results-<card>-<release>.tar.gz (card e.g. 4090 or 3080ti,
# release vX.Y.Z or release-unknown); older names put a numeric card prefix first.
ATTACHMENT_URL_PATTERN = re.compile(
    r'https://github\.com/user-attachments/files/[1-9][0-9]{0,19}/'
    r'(?:[1-9][0-9]{2,3}-)?share-results(?:-[a-z0-9]{1,24})?'
    r'(?:-v[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}|-release-unknown)?\.tar\.gz')


class Refused(Exception):
    """Stable, non-sensitive reason code, never untrusted exception text."""


def need(condition, reason):
    """Require condition to be true; otherwise raise Refused with the fixed reason code."""
    if not condition:
        raise Refused(reason)


def integer(value, low=0, high=10**15):
    """Return a plain int inside inclusive low/high bounds; reject bools and other types."""
    need(type(value) is int and low <= value <= high, 'INTEGER_RANGE')
    return value


def number(value, low=0, high=10**15):
    """Return a finite int or float inside inclusive bounds, or raise NUMBER_RANGE."""
    need(type(value) in (int, float) and math.isfinite(value) and low <= value <= high, 'NUMBER_RANGE')
    return value


def enum(value, choices, reason='ENUM'):
    """Return an allowlisted string value; reject other types with the supplied reason."""
    need(type(value) is str and value in choices, reason)
    return value


def digest(data):
    """Return the lowercase SHA-256 hex digest of the supplied bytes."""
    return hashlib.sha256(data).hexdigest()


def json_bytes(value):
    """Serialize JSON as deterministic UTF-8 bytes; refuse nonfinite numbers."""
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + '\n').encode()


def load_json(raw, limit=MAX_PROPOSAL):
    """Decode bounded UTF-8 JSON with duplicate-key and numeric limits.

    raw is a byte string and limit is its maximum length. Return the decoded
    value; invalid encoding, syntax, depth, keys or numbers raise fixed Refused
    codes. Decoder hooks below never include raw input in an error.
    """
    need(len(raw) <= limit, 'JSON_LIMIT')
    def pairs(rows):
        """Build one decoded object while rejecting repeated keys instead of overwriting them."""
        result = {}
        for key, value in rows:
            need(key not in result, 'JSON_DUPLICATE_KEY')
            result[key] = value
        return result
    def parse_int(value):
        """Decode a JSON integer token only when its text is at most 18 characters."""
        need(len(value) <= 18, 'JSON_NUMBER_LIMIT')
        return int(value)
    def parse_float(value):
        """Decode a bounded JSON float token and reject overflow or nonfinite results."""
        need(len(value) <= 64, 'JSON_NUMBER_LIMIT')
        result = float(value)
        need(math.isfinite(result), 'JSON_NUMBER_LIMIT')
        return result
    def constant(_):
        """Reject JSON NaN/Infinity constants with a non-sensitive numeric-limit reason."""
        raise Refused('JSON_NUMBER_LIMIT')
    try:
        return json.loads(raw.decode('utf-8'), object_pairs_hook=pairs,
                          parse_int=parse_int, parse_float=parse_float, parse_constant=constant)
    except (UnicodeError, ValueError, RecursionError):
        raise Refused('JSON_FORMAT') from None


def catalog():
    """Read and decode the release catalogue stored beside this script."""
    return load_json(CATALOG_PATH.read_bytes())


def is_release(value):
    """Return True for a plain release number vX.Y.Z."""
    return type(value) is str and RELEASE_VERSION.fullmatch(value) is not None


def release_schema(version):
    """Select the parser: a catalogued release keeps its recorded schema, every later release uses Share v3."""
    entry = catalog().get(version)
    if entry is None:
        need(is_release(version), 'VERSION_UNKNOWN')
        return SHARE_V3
    return enum(entry.get('share_schema', SHARE_V2), (SHARE_V2, SHARE_V3), 'SCHEMA')


def share_suites(schema):
    return V3_SUITES if schema == SHARE_V3 else SUITES


def native_unit(schema):
    return 'NS' if schema == SHARE_V3 else 'GPU_TICKS'


def gpu_category(value):
    """Resolve a bounded GPU name to a fixed category, or return None.

    Only the corresponding vendor family's optional prefixes are accepted.
    Whitespace/case, the bounded PCI suffix, the spacing of one memory size
    and the Laptop alias are normalized; Ti, Super, D, v2, OEM, Laptop and
    memory-size identities are never merged. A memory size is dropped only
    for a model that has no memory-size categories (RTX 3090 24GB).
    """
    if type(value) is not str or len(value) > 160:
        return None
    value = re.sub(r' \(PCI [0-9a-f]{4}:[0-9a-f]{4}\)$', '', value, flags=re.I)
    value = ' '.join(value.split()).casefold()
    value = MEMORY_TOKEN.sub(r' \1gb', value, count=1)
    # Laptop aliases remain Laptop; no suffix or model is discarded.
    if value.endswith(' laptop'):
        value += ' gpu'
    key = gpu_name_category(value)
    bare = MEMORY_TOKEN.sub('', value, count=1)
    if key is None and bare != value and not MEMORY_TOKEN.search(bare):
        key = gpu_name_category(bare)
        if key in MEMORY_VARIANTS.values():
            return None
    return key


def gpu_name_category(value):
    """Match one normalized, casefolded GPU name exactly against GPUS, or return None."""
    prefixes = {'NVIDIA': r'(?:nvidia )?(?:geforce )?', 'AMD': r'(?:amd )?(?:radeon )?',
                'Intel': r'(?:intel )?'}
    for key, name in GPUS.items():
        vendor = key.split('/')[0]
        canonical = name.casefold()
        if re.fullmatch(prefixes[vendor] + re.escape(canonical), value):
            return key
        # NVIDIA's GeForce brand is an explicit disambiguator for a missing RTX
        # prefix. Do not accept bare numbers or alter Ti/Super/D/Laptop suffixes.
        if vendor == 'NVIDIA' and canonical.startswith('rtx ') and re.fullmatch(
                r'(?:nvidia )?geforce ' + re.escape(canonical[4:]), value):
            return key
    return None


def gpu_pci(gpu, value):
    """Return a canonical vendor/device ID consistent with pinned NVIDIA model data.

    Refuse malformed, unknown and contradictory IDs separately. This checks
    self-reported field consistency only; subsystem identity, physical hardware,
    execution and provenance are not authenticated. Unmapped models fail closed.
    """
    need(type(value) is str and re.fullmatch('[0-9a-f]{4}:[0-9a-f]{4}', value, re.I),
         'GPU_PCI_FORMAT')
    value = value.lower()
    models = pci_models()
    need(gpu in models and any(value in ids for ids in models.values()), 'GPU_PCI_UNVERIFIED')
    need(value in models[gpu], 'GPU_PCI_MISMATCH')
    return value


def memory_size_unverified(gpu, pci):
    """Return whether a memory-size category's PCI ID also belongs to a sibling size.

    Then only the Issue form names the size (RTX 5060 Ti 8GB/16GB share 10de:2d04).
    """
    base = MEMORY_VARIANTS.get(gpu)
    models = pci_models()
    return base is not None and any(pci in models.get(key, ()) for key, other in MEMORY_VARIANTS.items()
                                    if other == base and key != gpu)


def size_category(claimed, archive, pci):
    """The record category for a claimed and an archive GPU category, or None when they name different models.

    The more specific memory-size category wins: the claimed size (RTX 3080 12GB over the archive's RTX 3080),
    the archive's own size (RTX 3050 4GB Laptop GPU over a claimed RTX 3050 Laptop GPU), or, for an unsized
    claim, the one size whose PCI list alone holds the ID (RTX 3080 10de:220a -> 12GB). The PCI ID must
    still belong to the returned category (gpu_pci).
    """
    if claimed == archive:
        if claimed in MEMORY_VARIANTS.values():
            models = pci_models()
            sizes = [key for key, base in MEMORY_VARIANTS.items() if base == claimed and pci in models.get(key, ())]
            if len(sizes) == 1:
                return sizes[0]
        return claimed
    if MEMORY_VARIANTS.get(claimed) == archive:
        return claimed
    if MEMORY_VARIANTS.get(archive) == claimed:
        return archive
    return None


def pci_models():
    """Load and validate the pinned model -> PCI ID table."""
    data = load_json(Path(__file__).with_name('community_gpu_pci.json').read_bytes(), MAX_MEMBER)
    need(type(data) is dict and data.get('schema') == 'ndx12.gpu-pci.v1' and
         type(data.get('models')) is dict, 'PROPOSAL_SCHEMA')
    models = data['models']
    need(all(key in GPUS and key.startswith('NVIDIA/') and type(ids) is list and
             0 < len(ids) <= 32 and len(set(ids)) == len(ids) and
             all(type(x) is str and re.fullmatch('10de:[0-9a-f]{4}', x) for x in ids)
             for key, ids in models.items()), 'PROPOSAL_SCHEMA')
    return models


def issue_fields(issue):
    """Parse a bounded Issue body into unique Markdown heading/value fields.

    Return stripped field text. Malformed bodies, excess bytes or duplicate
    headings raise Refused; no field content is executed or treated as a path.
    """
    need(type(issue) is dict and type(issue.get('body')) is str, 'ISSUE_FORMAT')
    need(len(issue['body'].encode()) <= MAX_ISSUE, 'ISSUE_LIMIT')
    fields, current = {}, None
    for line in issue['body'].splitlines():
        if line.startswith('### '):
            current = line[4:].strip()
            need(current not in fields, 'ISSUE_DUPLICATE_FIELD')
            fields[current] = []
        elif current is not None:
            fields[current].append(line)
    return {name: '\n'.join(lines).strip() for name, lines in fields.items()}


def first_line(value):
    """Return the first nonempty response line, ignoring the form's no-response marker."""
    return next((line.strip() for line in value.splitlines() if line.strip() and line.strip() != '_No response_'), '')


def issue_fingerprint(issue):
    """Hash Issue content/state and only the two intake-eligibility labels.

    Comments, updated_at and unrelated/category labels are excluded so routine
    activity does not invalidate a proposal. Eligibility itself is checked
    separately; this digest is a content revision, not proof of authorization.
    """
    labels = {x if type(x) is str else x['name'] for x in issue.get('labels', [])}
    labels = sorted(labels.intersection(('benchmark:submission', 'benchmark:intake-approved')))
    return digest(json_bytes({'number': issue['number'], 'title': issue['title'],
        'body': issue.get('body', ''), 'state': issue['state'], 'labels': labels}))


def eligible(issue, manual=False):
    """Require an open results Issue, submission label and intake permission.

    manual permits the dispatch route; trusted authors or the approval label
    permit normal Issue intake. Return None on success, or raise a fixed
    eligibility refusal. Processing permission never accepts benchmark claims.
    """
    integer(issue.get('number'), 1, 2**31-1)
    need('pull_request' not in issue, 'NOT_ELIGIBLE')
    need(type(issue.get('title')) is str and issue['title'].startswith('[Results]') and
         issue.get('state') == 'open', 'NOT_ELIGIBLE')
    labels = [x if type(x) is str else x['name'] for x in issue.get('labels', [])]
    need('benchmark:submission' in labels, 'NOT_ELIGIBLE')
    trusted = issue.get('author_association') in ('OWNER', 'MEMBER', 'COLLABORATOR')
    need(manual or trusted or 'benchmark:intake-approved' in labels, 'AWAITING_INTAKE_APPROVAL')


def attachment_url(issue):
    """Return the one distinct attachment URL matching the bounded filename grammar.

    Missing or multiple supported URLs raise Refused. A GPU filename prefix
    is accepted only as a filename hint and never establishes hardware identity.
    """
    urls = set(re.findall(r'https://github\.com/user-attachments/files/[0-9]+/[A-Za-z0-9_.-]+', issue['body']))
    urls = {url for url in urls if ATTACHMENT_URL_PATTERN.fullmatch(url)}
    need(len(urls) == 1, 'ATTACHMENT_MISSING' if not urls else 'ATTACHMENT_AMBIGUOUS')
    return urls.pop()


DOWNLOAD_HOSTS = frozenset(('github.com', 'objects.githubusercontent.com',
    'github-production-user-asset-6210df.s3.amazonaws.com'))


def safe_download_url(url):
    """Require HTTPS, an allowlisted host and no credentials, fragment or foreign port."""
    try:
        parsed = urllib.parse.urlsplit(url)
        port = parsed.port
    except ValueError:
        raise Refused('ATTACHMENT_URL') from None
    need(parsed.scheme == 'https' and parsed.hostname in DOWNLOAD_HOSTS and
         port in (None, 443) and not parsed.username and not parsed.password and
         not parsed.fragment, 'ATTACHMENT_URL')


class DownloadRedirects(urllib.request.HTTPRedirectHandler):
    def __init__(self):
        """Initialize a fresh per-download redirect counter."""
        self.count = 0
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        """Validate each redirected URL and refuse chains longer than three hops."""
        self.count += 1
        need(self.count <= 3, 'ATTACHMENT_REDIRECT_LIMIT')
        safe_download_url(newurl)
        return super().redirect_request(request, fp, code, msg, headers, newurl)


def refuse_http_error(error, reason):
    """Close the error response without letting a cleanup failure replace the HTTP refusal."""
    with suppress(OSError):
        error.close()
    raise Refused(reason) from None


def download(url, opener=None):
    """Fetch one supported attachment URL using bounded, unauthenticated reads.

    An injected opener supports CPU tests; the default opener ignores proxy
    settings and validates redirects. Enforce compressed-byte and read-time
    budgets. Return bytes; permanent HTTP absence and transient transport
    failures use distinct fixed Refused codes. Nothing is extracted or run.
    """
    need(ATTACHMENT_URL_PATTERN.fullmatch(url), 'ATTACHMENT_URL')
    safe_download_url(url)
    opener = opener or urllib.request.build_opener(urllib.request.ProxyHandler({}), DownloadRedirects())
    request = urllib.request.Request(url, headers={'User-Agent': 'ndx12-community-intake/1', 'Accept': 'application/octet-stream'})
    result = bytearray()
    started = time.monotonic()
    try:
        with opener.open(request, timeout=15) as response:
            safe_download_url(response.geturl())
            length = response.headers.get('Content-Length')
            need(length is None or (length.isdigit() and int(length) <= MAX_COMPRESSED), 'COMPRESSED_LIMIT')
            while True:
                need(time.monotonic() - started < 45, 'ATTACHMENT_TIMEOUT')
                block = response.read(min(65536, MAX_COMPRESSED + 1 - len(result)))
                if not block:
                    break
                result.extend(block)
                need(len(result) <= MAX_COMPRESSED, 'COMPRESSED_LIMIT')
    except urllib.error.HTTPError as error:
        refuse_http_error(error, 'ATTACHMENT_GONE' if error.code in (404, 410) else 'ATTACHMENT_UNAVAILABLE')
    except (OSError, urllib.error.URLError, ValueError):
        raise Refused('ATTACHMENT_UNAVAILABLE') from None
    return bytes(result)


def octal(raw):
    """Decode a nonempty ASCII octal tar-header field, or raise TAR_NUMBER."""
    value = raw.rstrip(b'\0 ').lstrip(b' ')
    need(bool(value) and re.fullmatch(b'[0-7]+', value), 'TAR_NUMBER')
    return int(value, 8)


def read_share_members(compressed, *, include_summary=False):
    """Read supported JSON/CSV members from a bounded gzip/tar byte string.

    Return a dictionary of allowlisted relative names to bytes. Validate all
    headers, checksums, sizes, member counts and supported mtime-only PAX data;
    reject links, path overrides, duplicate files and malformed trailers.
    The optional summary is used only to read its buffer header. Graphics are ignored. No filesystem extraction or code
    execution occurs, and unsupported input raises a fixed Refused code.
    """
    need(0 < len(compressed) <= MAX_COMPRESSED, 'COMPRESSED_LIMIT')
    try:
        decoder = zlib.decompressobj(31)
        raw = decoder.decompress(compressed, MAX_EXPANDED + 1)
        need(len(raw) <= MAX_EXPANDED and not decoder.unconsumed_tail, 'EXPANDED_LIMIT')
        need(decoder.eof and not decoder.unused_data, 'GZIP_FORMAT')
    except zlib.error:
        raise Refused('GZIP_FORMAT') from None
    need(len(raw) % 512 == 0, 'TAR_TRUNCATED')
    position, count, files, seen = 0, 0, {}, set()
    pending_pax = False
    while position + 512 <= len(raw):
        header = raw[position:position+512]
        if not any(header):
            need(len(raw)-position >= 1024 and not any(raw[position:]) and not pending_pax, 'TAR_TRAILER')
            return files
        count += 1
        need(count <= MAX_MEMBERS, 'MEMBER_COUNT')
        need(octal(header[148:156]) == sum(header[:148]) + 256 + sum(header[156:]), 'TAR_CHECKSUM')
        need(header[257:263] in (b'ustar\0', b'ustar '), 'TAR_FORMAT')
        size = octal(header[124:136])
        need(size <= MAX_MEMBER, 'MEMBER_SIZE')
        position += 512
        end = position + size
        need(end <= len(raw), 'TAR_TRUNCATED')
        content = raw[position:end]
        position += ((size + 511) // 512) * 512
        kind = header[156:157]
        if kind == b'x':
            need(not pending_pax and size <= 1024, 'PAX_LIMIT')
            # Python tar.add emits fractional mtime. Never accept a path/link/size override.
            offset = 0
            while offset < len(content):
                space = content.find(b' ', offset, offset+8)
                need(space > offset and content[offset:space].isdigit(), 'PAX_FORMAT')
                length = int(content[offset:space])
                need(0 < length <= 128 and offset+length <= len(content), 'PAX_LIMIT')
                record = content[space+1:offset+length]
                need(re.fullmatch(b'mtime=[0-9]{1,12}(?:\\.[0-9]{1,9})?\n', record), 'PAX_FIELD')
                offset += length
            pending_pax = True
            continue
        need(kind in (b'0', b'\0', b'5') and not any(header[157:257]), 'TAR_TYPE')
        pending_pax = False
        try:
            name = header[:100].split(b'\0', 1)[0].decode('ascii')
            prefix = header[345:500].split(b'\0', 1)[0].decode('ascii')
        except UnicodeError:
            raise Refused('TAR_PATH') from None
        name = prefix + '/' + name if prefix else name
        if name.startswith('./'):
            name = name[2:]
        if kind == b'5':
            need(name.rstrip('/') in ('ndx12-results', 'ndx12-results/charts') and size == 0, 'TAR_DIRECTORY')
            continue
        need(name.startswith('ndx12-results/'), 'TAR_PATH')
        rel = name[len('ndx12-results/'):]
        need(rel in FILES, 'MEMBER_NOT_ALLOWLISTED')
        need(rel not in seen, 'DUPLICATE_MEMBER')
        seen.add(rel)
        # HTML and uploaded images are intentionally never parsed or copied.
        if rel.endswith('.csv') or rel == 'run.json' or (include_summary and rel == 'summary.txt'):
            files[rel] = content
    raise Refused('TAR_TRAILER')


REASONS = frozenset(('OK', 'INPUT_FORMAT', 'ISSUE_FORMAT', 'ISSUE_LIMIT',
    'ISSUE_DUPLICATE_FIELD', 'GPU_UNKNOWN', 'GPU_MISMATCH', 'GPU_PCI_FORMAT',
    'GPU_PCI_UNVERIFIED', 'GPU_PCI_MISMATCH', 'VERSION_UNKNOWN',
    'VERSION_MISMATCH', 'IDENTITY_MISMATCH', 'DRIVER_MISMATCH', 'RUN_CLAIM_MISMATCH',
    'ATTACHMENT_MISSING', 'ATTACHMENT_AMBIGUOUS', 'ATTACHMENT_URL',
    'ATTACHMENT_REDIRECT_LIMIT', 'ATTACHMENT_UNAVAILABLE', 'ATTACHMENT_TIMEOUT', 'ATTACHMENT_GONE',
    'COMPRESSED_LIMIT', 'EXPANDED_LIMIT', 'GZIP_FORMAT', 'MEMBER_COUNT',
    'MEMBER_SIZE', 'TAR_TRUNCATED', 'TAR_TRAILER', 'TAR_CHECKSUM', 'TAR_FORMAT',
    'TAR_NUMBER', 'TAR_PATH', 'TAR_TYPE', 'TAR_DIRECTORY', 'PAX_LIMIT',
    'PAX_FORMAT', 'PAX_FIELD', 'MEMBER_NOT_ALLOWLISTED', 'DUPLICATE_MEMBER',
    'MISSING_DATA', 'JSON_LIMIT', 'JSON_FORMAT', 'JSON_DUPLICATE_KEY',
    'JSON_NUMBER_LIMIT', 'INTEGER_RANGE', 'NUMBER_RANGE', 'ENUM', 'SCHEMA',
    'CSV_FORMAT', 'CSV_HEADER', 'CSV_LIMIT', 'CSV_VALUE', 'PROCESS_SCHEDULE',
    'PROCESS_CONTRADICTION', 'COUNTS_MISMATCH', 'MEASUREMENT_STATUS_MISMATCH',
    'MEASUREMENTS_MISSING', 'UNITS_MISMATCH', 'CLOCK_FORMAT', 'PROPOSAL_SCHEMA'))
WARNINGS = frozenset(('UNVERIFIED_SUBMISSION', 'NO_INDEPENDENT_GPU_RERUN',
    'RAW_READBACKS_NOT_INCLUDED', 'IDENTITY_SELF_REPORTED', 'BACKGROUND_NOT_ASSESSED',
    'REVIEW_ISSUE_CONTEXT', 'CLOCKS_NOT_PROVEN_PER_DISPATCH', 'SEPARATE_TIMING_UNITS',
    'KERNEL_RECORDS_REPORTED', 'KERNEL_RECORDS_NOT_AVAILABLE', 'NONCOMPLETE_RUN',
    'MEMORY_SIZE_NOT_VERIFIED', 'PACKAGE_NOT_CATALOGUED'))
# Warnings that depend on the submitted data; every other warning is always present.
DATA_WARNINGS = frozenset(('KERNEL_RECORDS_REPORTED', 'KERNEL_RECORDS_NOT_AVAILABLE', 'NONCOMPLETE_RUN',
                           'MEMORY_SIZE_NOT_VERIFIED', 'PACKAGE_NOT_CATALOGUED'))
PROCESS_COLUMNS = ['suite', 'case', 'variant', 'path', 'repeat', 'submission',
                   'completion', 'correctness', 'timing', 'kernel_records', 'status']
COMPUTE_COLUMNS = ['case', 'attempt', 'work_ticks', 'empty_ticks', 'clock_mode',
                  'requested_core_mhz', 'requested_memory_mhz', 'telemetry', 'series_status']
FRAME_COLUMNS = ['test', 'shape', 'arm', 'round', 'process_median_ticks', 'first_ticks',
                 'warmup_ticks', 'empty_before_ticks', 'empty_after_ticks', 'clock_mode', 'telemetry']


def claims(issue):
    """Return recognized GPU, release, numeric driver and parsed Issue fields.

    Ambiguous/unsupported identities become None; a release field without any
    release number gives ''; malformed form structure raises Refused. Driver
    descriptions are bounded and never copied as prose.
    """
    fields = issue_fields(issue)
    gpu = gpu_category(first_line(fields.get('GPU model', '')))
    text = first_line(fields.get('Benchmark version', ''))
    # Capture the entire claimed release token: a stable prefix of a prerelease
    # or patch build must not be mistaken for an approved release.
    if re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', text):
        text = 'v' + text
    # The installer file name names its release: NDX12-Benchmark-v0.1.7.run.
    versions = set(x.lower().removesuffix('.run') for x in re.findall(
        r'\bv[0-9]+\.[0-9]+\.[0-9]+[^\s,;)]*', text, re.I))
    # No release in the field ("Other or unknown", empty): the archive's own release is used.
    version = '' if not versions else versions.pop() if len(versions) == 1 else None
    version = version if version == '' or is_release(version) else None
    driver = first_line(fields.get('GPU driver version', ''))
    stack = r'(?:NVIDIA )?(?:Open|proprietary)(?: kernel module)?'
    match = re.fullmatch('(' + DRIVER_VERSION + r')(?:,? (?:'+stack+r'|\('+stack+r'\)))?', driver, re.I)
    return gpu, version, match.group(1) if match else None, fields


def schedule(suite):
    """Return the exact suite/case/variant/path/repeat keys expected for one known suite."""
    cases = ('affine', 'affine515', 'parallel-sort') if suite == 'compute' else (
        ('128x128', '32x512', '16x1024') if suite == 'd4' else ('64x64', '127x65'))
    variants = {'compute': ('',), 'd4': ('B', 'D4'),
                'k': ('root-scalar', 'root-uint4'),
                'kw': ('wave-root-scalar', 'wave-root-uint4')}[suite]
    return {(suite, case, variant, path, repeat)
            for case in cases for path in ('native', 'vulkan')
            for variant in (variants if path == 'native' else ('',))
            for repeat in range(1, 8)}


def v3_schedule(suite, keys, vulkan):
    """Allow complete desktop schedules, with optional Q8PL or a single Compute case.

    A case or arm that a later release adds (for example parallel-sort4096-1)
    is accepted with all of its repeats; the known schedule stays required.
    """
    base = schedule(suite) if suite in SUITES else set()
    repeats = range(1, 4) if suite in NATIVE_ONLY else range(1, 8)
    if suite in V3_FRAME_SUITES:
        _, case, variants = V3_FRAME_SUITES[suite]
        base = {(suite, case, arm, 'native', repeat) for arm in variants for repeat in repeats}
        if suite not in NATIVE_ONLY:
            base |= {(suite, case, '', 'vulkan', repeat) for repeat in repeats}
    if suite == 'compute':
        cases = {key[1] for key in keys} & {key[1] for key in base}
        need(len(cases) in (1, 3), 'PROCESS_SCHEDULE')
        base = {key for key in base if key[1] in cases}
    if suite == 'd4' and any(key[2] == 'Q8PL' for key in keys):
        base |= {(s, case, 'Q8PL', path, repeat)
                 for s, case, arm, path, repeat in base if arm == 'D4'}
    known = {key[1:4] for key in base}
    native_arms = {arm for _, arm, path in known if path == 'native'}
    for case, variant, path in {key[1:4] for key in keys} - known:
        need(SCHEDULE_NAME.fullmatch(case) and path in ('native', 'vulkan'), 'PROCESS_SCHEDULE')
        if path == 'native' and suite != 'compute':
            need(variant in native_arms or SCHEDULE_NAME.fullmatch(variant), 'PROCESS_SCHEDULE')
        else:
            need(variant == '', 'PROCESS_SCHEDULE')
        base |= {(suite, case, variant, path, repeat) for repeat in repeats}
    return base if vulkan else {key for key in base if key[3] == 'native'}


def csv_rows(raw, columns):
    """Decode a bounded UTF-8 CSV with exact ordered headers and string fields.

    Return row dictionaries. Field-size and row-count limits are enforced;
    malformed CSV, extra/missing cells or unexpected headers raise Refused.
    """
    need(len(raw) <= MAX_MEMBER, 'CSV_LIMIT')
    csv.field_size_limit(4096)
    try:
        reader = csv.DictReader(io.StringIO(raw.decode('utf-8'), newline=''), strict=True)
        need(reader.fieldnames == columns, 'CSV_HEADER')
        result = []
        for row in reader:
            need(len(result) < MAX_PROCESSES and set(row) == set(columns) and
                 all(type(value) is str for value in row.values()), 'CSV_LIMIT')
            result.append(row)
        return result
    except (UnicodeError, csv.Error):
        raise Refused('CSV_FORMAT') from None


def csv_int(value, low=0, high=10**15):
    """Parse a bounded unsigned decimal CSV integer and enforce inclusive value limits."""
    need(type(value) is str and re.fullmatch(r'[0-9]{1,16}', value), 'CSV_VALUE')
    return integer(int(value), low, high)


def exact_timing_number(value):
    """Serialize an admitted finite decimal fraction as an int or exact decimal text.

    value comes from bounded timing validation or median arithmetic. Whole
    values remain integers; other values use canonical decimal strings with
    sufficient precision for the admitted inputs and even-sample medians.
    """
    if value.denominator == 1:
        return value.numerator
    with localcontext() as context:
        context.prec = 64  # At most 36 input digits, or 37 for an even-sample median.
        return format(Decimal(value.numerator) / Decimal(value.denominator), 'f').rstrip('0')


def csv_timing(value, halves=False):
    """Parse a bounded frame timing without exponent notation or binary-float conversion.

    halves restricts native medians to whole or half ticks; otherwise accept
    up to 20 fractional digits for Vulkan ns. Return an int or canonical
    decimal string and reject values outside 0..10^15 with Refused.
    """
    pattern = r'[0-9]{1,16}(?:\.(?:0|5))?' if halves else r'[0-9]{1,16}(?:\.[0-9]{1,20})?'
    need(type(value) is str and re.fullmatch(pattern, value), 'CSV_VALUE')
    result = Fraction(value)
    need(0 <= result <= 10**15, 'INTEGER_RANGE')
    return exact_timing_number(result)


def timing_fraction(value, halves=False):
    """Revalidate a typed timing value and return its exact Fraction representation.

    Accept plain bounded ints or canonical decimal strings produced by
    csv_timing; halves applies the native-median rule. Reject bools, floats,
    noncanonical text and malformed values before writer-side API effects.
    """
    if type(value) is int:
        return Fraction(integer(value))
    need(type(value) is str and csv_timing(value, halves) == value, 'PROPOSAL_SCHEMA')
    return Fraction(value)


def process_key(row):
    """Return the suite/case/variant/path/repeat tuple identifying one process."""
    return tuple(row[name] for name in ('suite', 'case', 'variant', 'path', 'repeat'))


def process_rows(raw, requested, schema=SHARE_V2):
    """Validate a complete requested process schedule and return sorted typed rows.

    raw is processes.csv bytes and requested lists known suites. Enforce unique
    keys, enum/range limits and cross-field status consistency, including
    NOT_RUN versus completed execution and VERIFIED evidence. Raise Refused
    on contradictions. Preparation and writer revalidation share this check.
    """
    modern = schema == SHARE_V3
    need(all(suite in share_suites(schema) for suite in requested), 'PROCESS_SCHEDULE')
    rows, keys = [], set()
    for row in csv_rows(raw, PROCESS_COLUMNS):
        row['repeat'] = csv_int(row['repeat'], 1, 7)
        key = process_key(row)
        need(row['suite'] in requested and key not in keys, 'PROCESS_SCHEDULE')
        keys.add(key)
        enum(row['status'], STATUSES)
        fields = {
            'submission': ('RETURNED', 'NOT_RECORDED', 'UNKNOWN', 'NOT_RUN', 'FAILED', 'HELD'),
            'completion': ('CLOSED', 'EXECUTED', 'NOT_RECORDED', 'UNKNOWN', 'NOT_RUN', 'FAILED', 'HELD'),
            'correctness': ('BOUNDED_CORRECTNESS_VERIFIED', 'NOT_RECORDED', 'UNKNOWN', 'NOT_RUN', 'FAILED'),
            'timing': ('OK', 'NOT_RECORDED', 'UNKNOWN', 'NOT_RUN', 'FAILED'),
        }
        if modern:
            if row['path'] == 'native':
                fields['submission'] += ('RETAINED_SESSION',)
            fields['completion'] += ('NOT_CLOSED',)
        for field, choices in fields.items():
            raw_value = row[field]
            if modern and raw_value not in choices:
                # Preserve the process outcome, normalize only unverified diagnostic fields.
                need(row['status'] != 'VERIFIED' and
                     (raw_value == '' or re.fullmatch(r'[A-Z][A-Z0-9_]{0,63}', raw_value)), 'ENUM')
                row[field] = 'NOT_RUN' if raw_value == '' and row['status'] == 'NOT_RUN' else 'UNKNOWN'
            else:
                enum(raw_value, choices)
        row['kernel_records'] = None if row['kernel_records'] == '' else csv_int(row['kernel_records'], 0, 100000)
        need(row['status'] != 'NOT_RUN' or row['completion'] not in ('CLOSED', 'EXECUTED'),
             'PROCESS_CONTRADICTION')
        if modern and row['status'] == 'NOT_RUN':
            need(row['submission'] not in ('RETURNED', 'RETAINED_SESSION')
                 and row['correctness'] != 'BOUNDED_CORRECTNESS_VERIFIED'
                 and row['timing'] != 'OK', 'PROCESS_CONTRADICTION')
        if row['status'] == 'VERIFIED':
            need(row['completion'] == ('CLOSED' if row['path'] == 'native' else 'EXECUTED') and
                 row['correctness'] == 'BOUNDED_CORRECTNESS_VERIFIED' and row['timing'] == 'OK' and
                 row['submission'] not in ('FAILED', 'HELD', 'NOT_RUN') and
                 (row['path'] != 'native' or row['submission'] == 'RETURNED'
                  or (modern and row['submission'] == 'RETAINED_SESSION')), 'PROCESS_CONTRADICTION')
        rows.append(row)
    if modern:
        vulkan = any(key[3] == 'vulkan' for key in keys)
        expected = set().union(*(v3_schedule(suite, {key for key in keys if key[0] == suite}, vulkan)
                                 for suite in requested))
    else:
        expected = set().union(*(schedule(suite) for suite in requested))
    need(keys == expected, 'PROCESS_SCHEDULE')
    return sorted(rows, key=process_key)


def counts(rows, reported, desktop=False):
    """Recalculate process status/completion totals and require matching reported ints."""
    need(type(reported) is dict, 'COUNTS_MISMATCH')
    actual = {'expected': len(rows), **{name: sum(r['status'] == status for r in rows)
        for name, status in zip(('verified', 'failed', 'held', 'not_run', 'unknown'), STATUSES)}}
    for name, value in actual.items():
        need(type(reported.get(name)) is int and reported[name] == value, 'COUNTS_MISMATCH')
    actual['completed'] = sum(row['completion'] in ('CLOSED', 'EXECUTED') for row in rows)
    # In the v3 archive, completed counts successful and failed correctness outcomes.
    expected_completed = actual['verified'] + actual['failed'] if desktop else actual['completed']
    need(type(reported.get('completed')) is int and reported['completed'] == expected_completed, 'COUNTS_MISMATCH')
    return actual


def measurements(files, processes, schema=SHARE_V2):
    """Match exported numeric samples exactly to VERIFIED process rows.

    files contains allowlisted CSV bytes and processes contains validated
    schedule rows. Reject missing/duplicate samples, invalid timing text or
    status mismatches. Return sorted sanitized measurements with the
    release's units and supported frame fractions.
    """
    result, seen = [], set()
    by_key = {process_key(row): row for row in processes}
    names = [('compute', 'native', 'samples.csv'), ('compute', 'vulkan', 'compute-vulkan-samples.csv')]
    modern = schema == SHARE_V3
    frames = [('d4', 'test1-d4'), ('k', 'test2-k'), ('kw', 'test3-kw')]
    if modern:
        frames += [(suite, spec[0]) for suite, spec in V3_FRAME_SUITES.items()]
    for suite, prefix in frames:
        names.append((suite, 'native', prefix+'-processes.csv'))
        if suite not in NATIVE_ONLY:
            names.append((suite, 'vulkan', prefix+'-vulkan-processes.csv'))
    for suite, path, name in names:
        if name not in files:
            continue
        native = path == 'native'
        suffix = 'ns' if modern or not native else 'ticks'
        if suite == 'compute':
            columns = [x.replace('ticks', suffix) for x in COMPUTE_COLUMNS] if native else [
                'case', 'attempt', 'work_ns', 'empty_ns', 'order', 'clock_mode',
                'requested_core_mhz', 'requested_memory_mhz', 'telemetry', 'series_status']
        else:
            columns = [x.replace('ticks', suffix) for x in FRAME_COLUMNS]
        if modern and native:
            columns += ['native_code']
        for row in csv_rows(files[name], columns):
            if suite == 'compute':
                case, variant, repeat = row['case'], '', csv_int(row['attempt'], 1, 7)
                parse = csv_timing if modern and not native else csv_int
                value = parse(row['work_'+suffix])
                parse(row['empty_'+suffix])
                for key in ('requested_core_mhz', 'requested_memory_mhz'):
                    if row[key] != '':
                        csv_int(row[key], 0, 100000)
                need(row['series_status'] == 'BOUNDED_SERIES_VERIFIED', 'MEASUREMENT_STATUS_MISMATCH')
                if not native:
                    enum(row['order'], ('native-first', 'vulkan-first'))
            else:
                need(row['test'] == suite, 'CSV_VALUE')
                case, variant = row['shape'], row['arm'] if native else ''
                need(native or row['arm'] == 'vulkan', 'CSV_VALUE')
                repeat = csv_int(row['round'], 0, 6) + 1
                value = csv_timing(row['process_median_'+suffix], halves=native)
                for key in ('first_', 'warmup_', 'empty_before_', 'empty_after_'):
                    if native:
                        csv_int(row[key+suffix])
                    else:
                        csv_timing(row[key+suffix])
            if modern and native:
                enum(row['native_code'], NATIVE_CODES)
            item = {'suite': suite, 'case': case, 'variant': variant, 'path': path,
                    'repeat': repeat, 'value': value, 'unit': native_unit(schema) if native else 'NS',
                    'clock_mode': enum(row['clock_mode'], CLOCK_MODES),
                    'telemetry': enum(row['telemetry'], (TELEMETRY_MODES + ('BEFORE_AFTER',)) if modern else TELEMETRY_MODES)}
            key = process_key(item)
            need(key not in seen and key in by_key and by_key[key]['status'] == 'VERIFIED', 'MEASUREMENT_STATUS_MISMATCH')
            seen.add(key)
            result.append(item)
    need(seen == {process_key(p) for p in processes if p['status'] == 'VERIFIED'}, 'MEASUREMENTS_MISSING')
    return sorted(result, key=process_key)


def sanitized_run(run, processes, *, desktop=False):
    """Validate reported run/step counts against processes and return a sanitized summary.

    Check suite completion/not-started claims, negative outcomes, units and
    reported clock envelopes. Preserve bounded caveats and failure presence,
    not raw private error details. Consistency does not qualify GPU execution
    or establish that reported clocks/provenance are independently verified.
    """
    need(type(run) is dict, 'SCHEMA')
    schema = enum(run.get('schema'), (SHARE_V2, SHARE_V3), 'SCHEMA')
    allowed = share_suites(schema)
    need(type(run.get('units')) is dict and type(run.get('run')) is dict, 'SCHEMA')
    need(run['units'].get('native') == native_unit(schema) and run['units'].get('vulkan') == 'NS', 'UNITS_MISMATCH')
    meta = run['run']
    overall = meta['overall']
    if desktop and overall in ('NOT_COMPLETE_NATIVE_SESSION_HELD', 'NOT_COMPLETE_NATIVE_SESSION_NOT_CLEAN',
                               'NOT_COMPLETE_REPORT_FINALIZATION'):
        overall = 'HELD' if overall.endswith('_HELD') else 'INCOMPLETE'
    enum(overall, ('COMPLETE', 'PARTIAL', 'STOPPED', 'FAILED', 'HELD', 'INCOMPLETE', 'UNCERTAIN'))
    clocks = meta['clocks']
    if desktop and type(clocks) is dict:
        exact_keys(clocks, ('mode', 'core_mhz', 'memory_mhz'))
        need(clocks['mode'] == 'LOCK_REQUESTED', 'CLOCK_FORMAT')
        integer(clocks['core_mhz'], 1, 100000)
        integer(clocks['memory_mhz'], 1, 100000)
        clocks = 'lock-requested'
    clock_modes = ('unchanged', 'locked', 'manual', 'not-recorded')
    if schema == SHARE_V3:
        clock_modes += ('lock-requested',)
    enum(clocks, clock_modes)
    total = counts(processes, run['totals'], desktop)
    requested = meta['requested']
    completed, not_started = meta['completed'], meta['not_started']
    for suites in (completed, not_started):
        need(type(suites) is list and all(type(x) is str and x in requested for x in suites) and
             len(set(suites)) == len(suites), 'RUN_CLAIM_MISMATCH')
    need(not set(completed).intersection(not_started), 'RUN_CLAIM_MISMATCH')
    failure_reported = meta['failed'] is not None
    steps = []
    need(type(run['steps']) is list and len(run['steps']) <= len(allowed), 'SCHEMA')
    seen = set()
    for step in run['steps']:
        need(type(step) is dict, 'SCHEMA')
        suite = enum(step['suite'], allowed)
        need(suite not in seen, 'SCHEMA')
        seen.add(suite)
        subset = [p for p in processes if p['suite'] == suite]
        c = counts(subset, step['counts'], desktop)
        status = step['status']
        if desktop and status in ('UNKNOWN', 'NOT_STARTED'):
            status = 'UNCERTAIN' if status == 'UNKNOWN' else 'NOT_RUN'
        enum(status, ('COMPLETE', 'PARTIAL', 'STOPPED', 'FAILED', 'HELD', 'NOT_RUN', 'INCOMPLETE', 'UNCERTAIN'))
        need((suite in completed) == (status == 'COMPLETE') and
             (suite not in not_started or status == 'NOT_RUN'), 'RUN_CLAIM_MISMATCH')
        if status == 'COMPLETE':
            need(c['verified'] == c['expected'] == c['completed'], 'COUNTS_MISMATCH')
        elif status == 'NOT_RUN':
            need(c['completed'] == c['verified'] == 0 and c['not_run'] == c['expected'], 'COUNTS_MISMATCH')
        clock = step.get('clock_check', {})
        if desktop and clock is None:
            clock = {}
        need(type(clock) is dict, 'SCHEMA')
        q = clock.get('status', 'NOT_RECORDED')
        if desktop and q in ('UNREADABLE', 'NOT_SHOWN'):
            q = 'NOT_RECORDED'
        enum(q, ('QUALIFIED', 'NOT_QUALIFIED', 'NOT_RECORDED'))
        envelope = clock.get('relative_rate_range' if desktop else 'envelope_ns_per_tick')
        if envelope is not None:
            need(type(envelope) is list and len(envelope) == 2, 'CLOCK_FORMAT')
            for value in envelope:
                number(value, 0.000001, 1000)
            need(envelope[0] <= envelope[1], 'CLOCK_FORMAT')
        need(q != 'QUALIFIED' or envelope is not None, 'CLOCK_FORMAT')
        steps.append({'suite': suite, 'status': status, 'counts': c,
                      'reported_clock_qualification': q, 'reported_ns_per_tick_envelope': envelope})
    need(seen == set(meta['requested']) and sum(x['counts']['completed'] for x in steps) == total['completed'], 'COUNTS_MISMATCH')
    if overall == 'COMPLETE':
        need(total['verified'] == total['expected'] == total['completed'], 'COUNTS_MISMATCH')
        need(set(completed) == set(requested) and not not_started and not failure_reported,
             'RUN_CLAIM_MISMATCH')
    return {'overall': overall, 'clocks': clocks, 'failure_reported': failure_reported,
            'counts': total, 'steps': sorted(steps, key=lambda x: x['suite'])}


def base_proposal(issue):
    """Seed a manual-review proposal with Issue identity, revision and recognized claims."""
    try:
        gpu, version, _, _ = claims(issue)
    except Refused:
        gpu, version = None, None
    return {'schema': 'ndx12.community-intake.v2', 'issue': integer(issue['number'], 1, 2**31-1),
            'source_revision': issue_fingerprint(issue), 'bundle_sha256': None,
            'claimed_gpu': gpu, 'claimed_version': version or None, 'archive_gpu': None,
            'archive_version': None, 'driver': None, 'pci': None, 'state': 'MANUAL_REVIEW',
            'reason': 'INPUT_FORMAT', 'run': None, 'processes': [], 'measurements': [],
            'warnings': sorted(WARNINGS - DATA_WARNINGS)}


def reported_buffers(summary):
    """Read only the benchmark's buffer enums from the first summary paragraph."""
    header, separator, _ = summary[:4096].replace(b'\r\n', b'\n').partition(b'\n\n')
    if not separator or not header.startswith(b'Run: '):
        return None
    lines = [line for line in header.splitlines() if line.startswith(b'Buffers:')]
    if len(lines) == 1:
        match = re.fullmatch(rb'Buffers: Native (VRAM|SYSMEM); Vulkan (VRAM|SYSMEM)\.'
                             rb'(?: Cache/transfer profiles differ\.)?', lines[0])
        if match:
            return {'native_dx12': match[1].decode('ascii'), 'vulkan': match[2].decode('ascii')}
    return None


def prepare(issue, compressed=None, fetch=download):
    """Build a sanitized proposal from an Issue and an optional share-bundle byte string.

    When compressed is absent, fetch the single supported attachment using
    fetch. Check claimed identities, schedules, counts and selected numeric
    CSV before returning DATA_READY. Permanent data refusals return a
    MANUAL_REVIEW proposal without measurements; transient download failures
    propagate for retry. No files are written and no benchmark is accepted.
    """
    result = base_proposal(issue)
    try:
        gpu, version, driver, fields = claims(issue)
        need(gpu is not None, 'GPU_UNKNOWN')
        need(version is not None, 'VERSION_UNKNOWN')
        data = compressed if compressed is not None else fetch(attachment_url(issue))
        result['bundle_sha256'] = digest(data)
        files = read_share_members(data, include_summary=True)
        need('run.json' in files and 'processes.csv' in files, 'MISSING_DATA')
        run = load_json(files['run.json'], MAX_MEMBER)
        need(type(run) is dict and type(run.get('identity')) is dict, 'SCHEMA')
        actual_version = run['identity'].get('public_version')
        result['archive_version'] = actual_version if is_release(actual_version) else None
        version = version or result['archive_version']
        need(version is not None, 'VERSION_UNKNOWN')
        need(result['archive_version'] == version, 'VERSION_MISMATCH')
        schema = release_schema(version)
        modern = schema == SHARE_V3
        need(run.get('schema') == schema, 'SCHEMA')
        need(modern or set(files) <= V2_FILES, 'MEMBER_NOT_ALLOWLISTED')
        need(all(type(run.get(field)) is dict for field in ('gpu', 'identity', 'units', 'run')), 'SCHEMA')
        actual_gpu = gpu_category(run.get('gpu', {}).get('model'))
        result['archive_gpu'] = actual_gpu
        need(actual_gpu is not None, 'GPU_UNKNOWN')
        # nvidia-smi names a memory size only for some GPUs; claim and archive must name one model.
        need(size_category(gpu, actual_gpu, None) is not None, 'GPU_MISMATCH')
        need(run['gpu'].get('status') == 'RECORDED', 'GPU_PCI_UNVERIFIED')
        pci = gpu_pci(actual_gpu, run['gpu'].get('pci'))
        gpu = size_category(gpu, actual_gpu, pci)
        need(gpu_pci(gpu, pci) == pci, 'GPU_PCI_MISMATCH')
        for model_text in (run['gpu']['model'], first_line(fields.get('GPU model', ''))):
            inline = re.search(r' \(PCI ([0-9a-f]{4}:[0-9a-f]{4})\)$', model_text, re.I)
            need(inline is None or inline.group(1).lower() == pci, 'GPU_PCI_MISMATCH')
        identity = run['identity']
        need(identity.get('schema') == schema and
             identity.get('status') in (INSTALL_STATES if modern else ('VERIFIED',)), 'IDENTITY_MISMATCH')
        pinned = {key: value for key, value in catalog().get(version, {}).items() if key != 'share_schema'}
        catalogued = bool(pinned) and all(type(identity.get(key)) is type(value) and identity[key] == value
                                          for key, value in pinned.items())
        # The legacy Share v2 releases stay pinned to their catalogue entry. A Share v3 package of another
        # build, or of a release without an entry, is recorded with PACKAGE_NOT_CATALOGUED.
        need(modern or catalogued, 'IDENTITY_MISMATCH')
        version_text = first_line(fields.get('Benchmark version', ''))
        packages = re.findall(r'\bpackage\s+(v[0-9]+-r[0-9]+)\b', version_text, re.I)
        hashes = re.findall(r'\b[0-9a-fA-F]{64}\b', version_text)
        need(all(x == identity.get('package_id') for x in packages) and
             all(x.lower() == identity.get('archive_sha256') for x in hashes), 'IDENTITY_MISMATCH')
        need(driver is not None and driver == run['gpu'].get('driver') and
             (modern or driver in LEGACY_DRIVERS), 'DRIVER_MISMATCH')
        requested = run['run'].get('requested')
        allowed = share_suites(schema)
        need(type(requested) is list and requested and len(requested) <= len(allowed) and
             all(x in allowed for x in requested) and len(set(requested)) == len(requested), 'SCHEMA')
        processes = process_rows(files['processes.csv'], requested, schema)
        sanitized = sanitized_run(run, processes, desktop=modern)
        run_claim = first_line(fields.get('Run status', ''))
        need(run_claim in ('Full test completed', 'Selected tests completed',
            'Stopped or interrupted before completion', 'Failed or refused to start', 'Unsure'), 'RUN_CLAIM_MISMATCH')
        # Completion means every requested process finished execution, not
        # that every process passed correctness or timing verification. Retain
        # the separate reported FAILED/PARTIAL state and successful samples.
        all_executed = sanitized['counts']['completed'] == sanitized['counts']['expected']
        if run_claim in ('Full test completed', 'Selected tests completed'):
            need(all_executed, 'RUN_CLAIM_MISMATCH')
        elif run_claim == 'Stopped or interrupted before completion':
            need(not all_executed, 'RUN_CLAIM_MISMATCH')
        elif run_claim == 'Failed or refused to start':
            need(not all_executed and
                 (sanitized['overall'] == 'FAILED' or sanitized['failure_reported']),
                 'RUN_CLAIM_MISMATCH')
        if run_claim == 'Full test completed':
            if modern:
                need(set(SUITES + ('fwht',)) <= set(requested) and
                     ('bounce' not in requested or 'sponza' in requested) and
                     {key[1] for key in schedule('compute')} <=
                     {row['case'] for row in processes if row['suite'] == 'compute'},
                     'RUN_CLAIM_MISMATCH')
            else:
                need(set(requested) == set(SUITES), 'RUN_CLAIM_MISMATCH')
        values = measurements(files, processes, schema)
        # The resolved size enters the record only together with the data it was checked on.
        result.update(claimed_gpu=gpu, claimed_version=version, driver=driver, pci=pci, state='DATA_READY',
                      reason='OK', run=sanitized, processes=processes, measurements=values)
        if modern:
            buffers = reported_buffers(files.get('summary.txt', b''))
            if buffers:
                result['reported_buffers'] = buffers
            result['warnings'].remove('SEPARATE_TIMING_UNITS')
        if not catalogued:
            result['warnings'].append('PACKAGE_NOT_CATALOGUED')
        if any(p['kernel_records'] for p in processes):
            result['warnings'].append('KERNEL_RECORDS_REPORTED')
        if any(p['kernel_records'] is None for p in processes):
            result['warnings'].append('KERNEL_RECORDS_NOT_AVAILABLE')
        if sanitized['overall'] != 'COMPLETE':
            result['warnings'].append('NONCOMPLETE_RUN')
        if memory_size_unverified(gpu, pci):
            result['warnings'].append('MEMORY_SIZE_NOT_VERIFIED')
    except Refused as error:
        if str(error) in TRANSIENT_ATTACHMENT:
            raise
        result['reason'] = str(error) if str(error) in REASONS else 'INPUT_FORMAT'
    except (KeyError, TypeError, ValueError, OverflowError, RecursionError):
        result['reason'] = 'INPUT_FORMAT'
    return result


def exact_keys(value, keys):
    """Require a dictionary with exactly the supplied keys, or raise PROPOSAL_SCHEMA."""
    need(type(value) is dict and set(value) == set(keys), 'PROPOSAL_SCHEMA')


def csv_text(rows, columns):
    """Serialize the supplied rows and ordered columns as UTF-8 CSV bytes with LF endings."""
    output = io.StringIO(newline='')
    writer = csv.DictWriter(output, columns, lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue().encode()


def validate_proposal(value):
    """Revalidate a typed proposal and return the same mapping on success.

    Schema/type decoding failures become PROPOSAL_SCHEMA; explicit integrity
    refusals retain their fixed reason. This is the public writer-side boundary
    used before rendering paths/content or making publisher API requests.
    """
    try:
        return _validate_proposal(value)
    except (KeyError, TypeError, AttributeError, ValueError, OverflowError, RecursionError):
        raise Refused('PROPOSAL_SCHEMA') from None


def _validate_proposal(value):
    """Enforce the complete typed-proposal allowlist without trusting prepared data.

    Validate identities, states, counts, canonical numeric values and warnings;
    rerun shared process/run checks and require measurements for exactly the
    VERIFIED keys. Manual-review records must contain no numeric payload.
    Return value unchanged or raise Refused, without network or file writes.
    """
    fields = {'schema', 'issue', 'source_revision', 'bundle_sha256',
        'claimed_gpu', 'claimed_version', 'archive_gpu', 'archive_version', 'driver', 'pci',
        'state', 'reason', 'run', 'processes', 'measurements', 'warnings'}
    if 'reported_buffers' in value:
        fields.add('reported_buffers')
        need(value['state'] == 'DATA_READY' and is_release(value['archive_version']) and
             release_schema(value['archive_version']) == SHARE_V3, 'PROPOSAL_SCHEMA')
        exact_keys(value['reported_buffers'], ('native_dx12', 'vulkan'))
        for placement in value['reported_buffers'].values():
            enum(placement, ('VRAM', 'SYSMEM'), 'PROPOSAL_SCHEMA')
    exact_keys(value, fields)
    need(value['schema'] == 'ndx12.community-intake.v2', 'PROPOSAL_SCHEMA')
    integer(value['issue'], 1, 2**31-1)
    for key in ('source_revision', 'bundle_sha256'):
        need((key == 'bundle_sha256' and value[key] is None) or
             (type(value[key]) is str and re.fullmatch('[0-9a-f]{64}', value[key])), 'PROPOSAL_SCHEMA')
    for key in ('claimed_gpu', 'archive_gpu'):
        need(value[key] is None or value[key] in GPUS, 'PROPOSAL_SCHEMA')
    for key in ('claimed_version', 'archive_version'):
        need(value[key] is None or is_release(value[key]), 'PROPOSAL_SCHEMA')
    need(value['driver'] is None or (type(value['driver']) is str and
                                     re.fullmatch(DRIVER_VERSION, value['driver'])), 'PROPOSAL_SCHEMA')
    enum(value['state'], ('DATA_READY', 'MANUAL_REVIEW'))
    enum(value['reason'], REASONS)
    need(type(value['warnings']) is list and len(value['warnings']) <= len(WARNINGS) and
         all(type(x) is str and x in WARNINGS for x in value['warnings']) and
         len(set(value['warnings'])) == len(value['warnings']), 'PROPOSAL_SCHEMA')
    need(type(value['processes']) is list and len(value['processes']) <= MAX_PROCESSES and
         type(value['measurements']) is list and len(value['measurements']) <= MAX_PROCESSES, 'PROPOSAL_SCHEMA')
    expected_warnings = WARNINGS - DATA_WARNINGS
    if value['state'] == 'MANUAL_REVIEW':
        need(value['pci'] is None, 'PROPOSAL_SCHEMA')
        need(value['reason'] != 'OK' and value['reason'] not in TRANSIENT_ATTACHMENT and value['run'] is None and
             not value['processes'] and not value['measurements'], 'PROPOSAL_SCHEMA')
    else:
        need(gpu_pci(value['archive_gpu'], value['pci']) == value['pci'], 'PROPOSAL_SCHEMA')
        need(value['claimed_gpu'] is not None and gpu_pci(value['claimed_gpu'], value['pci']) == value['pci'],
             'PROPOSAL_SCHEMA')
        if memory_size_unverified(value['claimed_gpu'], value['pci']):
            expected_warnings |= {'MEMORY_SIZE_NOT_VERIFIED'}
        need(value['reason'] == 'OK' and value['claimed_gpu'] is not None and
             size_category(value['claimed_gpu'], value['archive_gpu'], value['pci']) == value['claimed_gpu'] and
             value['claimed_version'] is not None and
             value['claimed_version'] == value['archive_version'] and value['driver'] is not None and
             value['bundle_sha256'] is not None, 'PROPOSAL_SCHEMA')
        schema = release_schema(value['archive_version'])
        modern = schema == SHARE_V3
        allowed = share_suites(schema)
        if modern:
            expected_warnings -= {'SEPARATE_TIMING_UNITS'}
            # Only the archive identity shows whether a catalogued release matched; a release
            # without a catalogue entry always carries the warning.
            if value['archive_version'] not in catalog() or 'PACKAGE_NOT_CATALOGUED' in value['warnings']:
                expected_warnings |= {'PACKAGE_NOT_CATALOGUED'}
        need(modern or value['driver'] in LEGACY_DRIVERS, 'PROPOSAL_SCHEMA')
        run = value['run']
        exact_keys(run, ('overall', 'clocks', 'failure_reported', 'counts', 'steps'))
        need(type(run['failure_reported']) is bool, 'PROPOSAL_SCHEMA')
        need(type(run['steps']) is list and 0 < len(run['steps']) <= len(allowed), 'PROPOSAL_SCHEMA')
        for c in [run['counts'], *(step.get('counts') for step in run['steps'])]:
            exact_keys(c, ('expected', 'completed', 'verified', 'failed', 'held', 'not_run', 'unknown'))
            for n in c.values():
                integer(n, 0, MAX_PROCESSES)
        requested = []
        input_steps = []
        for step in run['steps']:
            exact_keys(step, ('suite', 'status', 'counts', 'reported_clock_qualification', 'reported_ns_per_tick_envelope'))
            requested.append(enum(step['suite'], allowed))
            input_steps.append({'suite': step['suite'], 'status': step['status'], 'counts': step['counts'],
                'clock_check': {'status': step['reported_clock_qualification'],
                                'envelope_ns_per_tick': step['reported_ns_per_tick_envelope']}})
        need(len(set(requested)) == len(requested), 'PROPOSAL_SCHEMA')
        serialized = []
        for row in value['processes']:
            exact_keys(row, PROCESS_COLUMNS)
            integer(row['repeat'], 1, 7)
            if row['kernel_records'] is not None:
                integer(row['kernel_records'], 0, 100000)
            need(all(type(row[k]) is str for k in PROCESS_COLUMNS if k not in ('repeat', 'kernel_records')), 'PROPOSAL_SCHEMA')
            serialized.append({k: '' if v is None else str(v) for k, v in row.items()})
        normalized = process_rows(csv_text(serialized, PROCESS_COLUMNS), requested, schema)
        need(normalized == value['processes'], 'PROPOSAL_SCHEMA')
        again = sanitized_run({'schema': schema, 'units': {'native': native_unit(schema), 'vulkan': 'NS'},
            'run': {'overall': run['overall'], 'clocks': run['clocks'], 'requested': requested,
                    'completed': [x['suite'] for x in input_steps if x['status'] == 'COMPLETE'],
                    'not_started': [x['suite'] for x in input_steps if x['status'] == 'NOT_RUN'],
                    'failed': True if run['failure_reported'] else None},
            'totals': run['counts'], 'steps': input_steps}, normalized)
        need(again == run, 'PROPOSAL_SCHEMA')
        verified = {process_key(p) for p in normalized if p['status'] == 'VERIFIED'}
        seen = set()
        for row in value['measurements']:
            exact_keys(row, ('suite', 'case', 'variant', 'path', 'repeat', 'value', 'unit', 'clock_mode', 'telemetry'))
            integer(row['repeat'], 1, 7)
            if row['suite'] == 'compute' and (not modern or row['path'] == 'native'):
                integer(row['value'])
            else:
                timing_fraction(row['value'], halves=row['path'] == 'native')
            key = process_key(row)
            need(key in verified and key not in seen and
                 row['unit'] == (native_unit(schema) if row['path'] == 'native' else 'NS'), 'PROPOSAL_SCHEMA')
            enum(row['clock_mode'], CLOCK_MODES)
            enum(row['telemetry'], (TELEMETRY_MODES + ('BEFORE_AFTER',)) if modern else TELEMETRY_MODES)
            seen.add(key)
        need(seen == verified, 'PROPOSAL_SCHEMA')
        if any(p['kernel_records'] for p in normalized):
            expected_warnings |= {'KERNEL_RECORDS_REPORTED'}
        if any(p['kernel_records'] is None for p in normalized):
            expected_warnings |= {'KERNEL_RECORDS_NOT_AVAILABLE'}
        if run['overall'] != 'COMPLETE':
            expected_warnings |= {'NONCOMPLETE_RUN'}
    need(set(value['warnings']) == set(expected_warnings), 'PROPOSAL_SCHEMA')
    need(len(json_bytes(value)) <= MAX_PROPOSAL, 'PROPOSAL_SCHEMA')
    return value


def issue_only_reason(proposal):
    """Return the reason a validated proposal must stay in its source Issue."""
    if proposal['state'] != 'DATA_READY':
        return proposal['reason']
    if not proposal['measurements']:
        return 'NO_MEASUREMENTS'
    return None


def record_folder(proposal):
    """Build a results path only for validated measurements from a known GPU and release."""
    validate_proposal(proposal)
    need(issue_only_reason(proposal) is None, 'NO_PUBLISHABLE_RESULT')
    return ROOT + proposal['claimed_gpu'] + '/' + proposal['claimed_version'] + '/issue-' + str(proposal['issue'])


# These exact archives use NVIDIA semaphore timestamps with a nanosecond time base.
NATIVE_NANOSECOND_ARCHIVES = frozenset((
    'a4d707dd50fa9fa22d554732d4e97dfbb54c5ab4ce6fee225c7d554afd1f399a',  # v0.1.4
    'eed38c254c8e8cc8310c8fc84fbca6081696f114aadcb63cc584cb2828b448a5',  # v0.1.5
))


def format_gpu_duration(value, group=False, *, exact=False):
    """Display nanoseconds below 1 ms and milliseconds at or above 1 ms."""
    duration = Fraction(value)
    if duration >= 1_000_000:
        milliseconds = Decimal(exact_timing_number(duration / 1_000_000))
        if exact:
            return f'{milliseconds:f} ms'
        rounded = milliseconds.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        return format(rounded, 'f').rstrip('0').rstrip('.') + ' ms'
    number = exact_timing_number(duration)
    if group:
        number = format(Decimal(str(number)), ',f').replace(',', ' ')
    return f'{number} ns'


def report_measurements(proposal):
    """Project validated release measurements into nanoseconds without changing evidence.

    The catalogued NVIDIA packages emit semaphore timestamps in nanoseconds.
    Their historical share schema calls the native field GPU_TICKS.
    """
    validate_proposal(proposal)
    if proposal['state'] != 'DATA_READY':
        return []
    version = proposal['archive_version']
    need(release_schema(version) == SHARE_V3 or catalog()[version]['archive_sha256'] in NATIVE_NANOSECOND_ARCHIVES,
         'REPORT_TIMESTAMP_PROFILE')
    return [dict(row, unit='NS') for row in proposal['measurements']]


def summaries(proposal):
    """Group validated measurements and return exact count/median/min/max rows.

    Groups keep suite, case, variant, execution path and unit distinct.
    Fraction arithmetic retains decimal precision; frame aggregates remain
    medians of exported process medians, not independent GPU qualification.
    """
    groups = collections.defaultdict(list)
    for row in report_measurements(proposal):
        groups[(row['suite'], row['case'], row['variant'], row['path'], row['unit'])].append(Fraction(row['value']))
    return [{'suite': key[0], 'case': key[1], 'variant': key[2], 'path': key[3], 'unit': key[4],
             'n': len(values), 'median': exact_timing_number(statistics.median(values)),
             'minimum': exact_timing_number(min(values)), 'maximum': exact_timing_number(max(values))}
            for key, values in sorted(groups.items())]


MEMORY_EVIDENCE = {
    'v0.1.4': ('b47a4aab73ca4f54028b7e6c7dd4da0d9015b9fc46274a2a8df802211f671ca1',
               'fbd3fd01968c60ed67cb6c492be63bbc9dbd598f', 111),
    'v0.1.5': ('c448a959d9f08328a0b210f8be58a650e5e906088947856c4dbdf55523c9848e',
               '4a5a6001db6001db508224e4cf16b50289ac5a7a', 113),
}


def memory_backing(proposal):
    """Prefer explicitly reported data-buffer placement, then documented release evidence."""
    if proposal['state'] == 'DATA_READY' and 'reported_buffers' in proposal:
        return {'schema': 'ndx12.community-memory.v1', **{
            path: {'backing': placement, 'basis': 'REPORTED_RUN_SUMMARY', 'scope': 'data_buffers',
                   'bundle_sha256': proposal['bundle_sha256']}
            for path, placement in proposal['reported_buffers'].items()}}
    native = {'backing': 'UNKNOWN', 'scope': 'data_buffers', 'basis': 'NOT_RECORDED'}
    version = proposal['archive_version']
    evidence = MEMORY_EVIDENCE.get(version)
    identity = catalog().get(version)
    if proposal['state'] == 'DATA_READY' and evidence and identity and digest(json_bytes(identity)) == evidence[0]:
        native = {'backing': 'SYSMEM', 'scope': 'data_buffers',
                  'basis': 'RELEASE_ARTIFACT_DOCUMENTATION', 'release': version,
                  'release_artifact_sha256': identity['archive_sha256'],
                  'documentation_git_blob': evidence[1],
                  'evidence_url': 'https://github.com/' + REPOSITORY + '/blob/' + version +
                                  '/NDX12_GPU_Benchmark/README.md#L' + str(evidence[2])}
    return {'schema': 'ndx12.community-memory.v1', 'native_dx12': native,
            'vulkan': {'backing': 'NOT_RECORDED', 'basis': 'NOT_INFERRED_FROM_NATIVE'}}


def model_name(gpu):
    vendor = gpu.split('/')[0]
    return ('NVIDIA GeForce' if vendor == 'NVIDIA' else vendor) + ' ' + GPUS[gpu]


def result_label(proposal):
    return model_name(proposal['claimed_gpu']) + ' · ' + proposal['claimed_version']


# Reviewed historical observations are bound to both the submission and the exact share archive.
# Never import free-form OS strings, kernel identifiers or reporter prose.
REVIEWED_RUN_CONTEXT = {
    (3, '1a2e6db004472d83194e25ca09180b725ddc483a4ae78a2f7a2c2abcc9ffeba7'): {
        'reported_gpu_load': 'Concurrent ONNX workload'},
    (4, '96d095c11364e83cf196144c9aac341c1a7a0be43355ef90820b9a9a8ff29345'): {
        'reported_os': 'Ubuntu 26.04.1 LTS',
        'archive_url': 'https://github.com/user-attachments/files/34638824/share-results-v0.1.4.tar.gz'},
    (10, 'f424668009885acad705fc0baf2fd40bac7dd9154813926001e2360ad604d6ff'): {
        'reported_os': 'Ubuntu 26.04.1 LTS',
        'archive_url': 'https://github.com/user-attachments/files/34688925/share-results-v0.1.5.tar.gz'},
}


def run_context(proposal):
    version = proposal['archive_version']
    context = {'source_url': f'https://github.com/{REPOSITORY}/issues/{proposal["issue"]}',
               'bundle_sha256': proposal['bundle_sha256']}
    if release_schema(version) == SHARE_V2:
        # report_measurements admits this projection only for the pinned NVIDIA semaphore profiles.
        context['native_timestamp'] = {'source_field_unit': 'GPU_TICKS', 'published_unit': 'NS',
                                       'ns_per_tick': 1, 'basis': 'RELEASE_SEMAPHORE_TIMESTAMP',
                                       'release_artifact_sha256': catalog()[version]['archive_sha256']}
    context.update(REVIEWED_RUN_CONTEXT.get((proposal['issue'], proposal['bundle_sha256']), {}))
    return context


def chart_media(proposal, prefix='', *, distinguish_run=False):
    measured = {row['suite'] for row in proposal['measurements']}
    label = result_label(proposal)
    if distinguish_run:
        label += f' · Run {proposal["issue"]}'
    return '\n\n'.join(f'![{label} · {title}]({prefix}{name})'
                        for suite, (name, title) in CHARTS.items() if suite in measured)


def render(proposal):
    """Build the public charts from validated numbers, retaining the full export separately."""
    validate_proposal(proposal)
    if issue_only_reason(proposal):
        return {}
    folder = record_folder(proposal)
    rows = summaries(proposal)
    label = result_label(proposal)
    spec = importlib.util.spec_from_file_location('community_chart_renderer',
                                                  Path(__file__).with_name('community_charts.py'))
    renderer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(renderer)
    backing = memory_backing(proposal)
    context = run_context(proposal)
    source = context.get('archive_url', context['source_url'])
    files = {'README.md': (f'# [{label}]({source})\n\n' + chart_media(proposal) + '\n').encode(),
             'record.json': json_bytes(proposal),
             'run-context.json': json_bytes(context),
             'memory-backing.json': json_bytes(backing),
             'processes.csv': csv_text(proposal['processes'], PROCESS_COLUMNS),
             'measurements.csv': csv_text(report_measurements(proposal),
                 ['suite', 'case', 'variant', 'path', 'repeat', 'value', 'unit', 'clock_mode', 'telemetry']),
             'summary.csv': csv_text(rows, ['suite', 'case', 'variant', 'path', 'unit', 'n',
                                            'median', 'minimum', 'maximum'])}
    for step in proposal['run']['steps']:
        suite = step['suite']
        selected = [row for row in rows if row['suite'] == suite]
        if selected:
            name, title = CHARTS[suite]
            schedule = {(row['case'], row['variant'], row['path']) for row in proposal['processes']
                        if row['suite'] == suite}
            files[name] = renderer.render_suite(title, label, proposal, step, selected, schedule,
                                                format_gpu_duration, backing, context)
    return {folder + '/' + name: raw for name, raw in files.items()}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        """Refuse every GitHub API redirect so authorization cannot follow another URL."""
        raise Refused('API_REDIRECT')


class GitHub:
    """Fixed repository/API host; read-only unless explicitly constructed writable."""
    def __init__(self, token, writable=False, opener=None):
        """Create a fixed-repository client with an existing token and optional test opener.

        The default client permits GET only; writable explicitly enables POST.
        The default opener disables proxies/redirects. Client-generated refusals
        do not copy credential text.
        """
        need(type(token) is str and bool(token), 'API_TOKEN_MISSING')
        self.token, self.writable = token, writable
        self.opener = opener or urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())

    def request(self, method, endpoint, data=None):
        """Send a permitted GET/POST to a validated endpoint in the fixed repository.

        Return bounded decoded JSON. Reject absolute/traversing/encoded endpoint
        forms and disallowed methods before transport; HTTP or transport failures
        raise fixed Refused codes. POST requires a writable client; this method
        does not itself authorize intake or approve a benchmark result.
        """
        need(method == 'GET' or (method == 'POST' and self.writable), 'API_WRITE_DISABLED')
        need(type(endpoint) is str and not endpoint.startswith('/') and
             not any(c in endpoint for c in ('\r', '\n', '#', '\\', '%')), 'API_ENDPOINT')
        parsed = urllib.parse.urlsplit(endpoint)
        need(not parsed.scheme and not parsed.netloc and
             not any(part in ('.', '..') for part in parsed.path.split('/')), 'API_ENDPOINT')
        url = 'https://api.github.com/repos/' + REPOSITORY + '/' + endpoint
        request = urllib.request.Request(url, data=json_bytes(data) if data is not None else None,
            headers={'Authorization': 'Bearer ' + self.token, 'Accept': 'application/vnd.github+json',
                     'Content-Type': 'application/json', 'X-GitHub-Api-Version': '2022-11-28',
                     'User-Agent': 'ndx12-community-intake/1'}, method=method)
        try:
            with self.opener.open(request, timeout=20) as response:
                raw = response.read(MAX_API + 1)
            return load_json(raw, MAX_API)
        except urllib.error.HTTPError as error:
            refuse_http_error(error, 'API_' + str(error.code))
        except (OSError, urllib.error.URLError):
            raise Refused('API_UNAVAILABLE') from None

    def get(self, endpoint):
        """Return the bounded JSON response from a fixed-repository GET endpoint."""
        return self.request('GET', endpoint)

    def post(self, endpoint, data):
        """Send JSON with POST only when this client was explicitly made writable."""
        return self.request('POST', endpoint, data)


def event_issue(event):
    """Return the bounded Issue number and manual-dispatch flag for the workflow event.

    Read the event type from GITHUB_EVENT_NAME; reject unsupported events and
    malformed identifiers. The flag selects eligibility handling, not result
    acceptance or a grant of publication authority.
    """
    if os.environ.get('GITHUB_EVENT_NAME') == 'workflow_dispatch':
        inputs = event.get('inputs', {})
        need(type(inputs) is dict, 'EVENT_TYPE')
        value = inputs.get('issue_number')
        need(type(value) in (int, str) and re.fullmatch('[1-9][0-9]{0,9}', str(value)), 'ISSUE_NUMBER')
        mode = inputs.get('intake_mode', 'manual')
        need(type(mode) is str and mode in ('manual', 'label-reconciled'), 'EVENT_TYPE')
        # A categorizer-triggered retry is NOT a maintainer's manual approval.
        return integer(int(value), 1, 2**31-1), mode == 'manual'
    need(os.environ.get('GITHUB_EVENT_NAME') == 'issues', 'EVENT_TYPE')
    return integer(event.get('issue', {}).get('number'), 1, 2**31-1), False


def write_new(path, data):
    """Write bytes to a new path, refusing existing outputs and detected symlink components.

    Create missing parent directories; never overwrite evidence. Alias checks
    raise OUTPUT_ALIAS and exclusive creation can raise FileExistsError.
    Other filesystem errors propagate to the command boundary.
    """
    path = Path(path)
    need(not any(p.is_symlink() for p in (path, *path.parents)), 'OUTPUT_ALIAS')
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as output:
        output.write(data)


def report_intake_skip(issue_number, reason):
    """Expose an expected refusal in the job summary without enabling publication.

    Only fixed text and a bounded integer reach Actions commands/Markdown.
    No submission prose, attachment URLs or private exception messages are used.
    """
    notes = {
        'AWAITING_INTAKE_APPROVAL': (
            'Awaiting maintainer permission to process this outside submission.',
            'Keep the Issue OPEN. A maintainer must apply benchmark:intake-approved '
            'or explicitly dispatch the workflow. This does not validate results.'),
        'NOT_ELIGIBLE': (
            'Not eligible for automatic intake.',
            'The Issue must be OPEN, start with [Results], and carry the '
            'benchmark:submission label. Reopen/correct it before retrying.'),
    }
    if reason in notes:
        title, guidance = notes[reason]
    else:
        need(reason == 'NO_MEASUREMENTS' or (reason in REASONS and reason != 'OK'), 'INPUT_FORMAT')
        title = 'The submission remains in its source Issue.'
        guidance = 'Check the reported reason and supply a matching export with measurements before retrying.'
    print(reason)
    print('::warning title=Community benchmark intake::' + reason + ' - ' + title)
    summary = os.environ.get('GITHUB_STEP_SUMMARY')
    if summary:
        with open(summary, 'a', encoding='utf-8') as output:
            output.write('### Community benchmark intake — NOT PROCESSED\n\n'
                         + '- Source: Issue #' + str(issue_number) + '\n'
                         + '- Status: `' + reason + '`\n'
                         + '- ' + title + '\n'
                         + '- Next step: ' + guidance + '\n\n'
                         + '**UNVERIFIED:** No benchmark records, charts or draft '
                           'PR were created by this run.\n')


def prepare_main(argv=None):
    """Run preparation for a workflow event or explicit local JSON/archive fixtures.

    Event mode checks the repository, fetches the Issue and enforces eligibility.
    Local mode writes the validated diagnostic proposal. Event mode emits an
    artifact and ready=true only for classified exports with measurements. Return zero for success/expected ineligibility; other
    refusals propagate without pretending a ready artifact exists.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--event', type=Path)
    source.add_argument('--issue-json', type=Path, help='local read-only fixture, no GitHub API client')
    parser.add_argument('--bundle', type=Path, help='local archive fixture; never executed/extracted')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    if args.event:
        need(os.environ.get('GITHUB_REPOSITORY') == REPOSITORY, 'REPOSITORY')
        event = load_json(args.event.read_bytes(), MAX_API)
        issue_number, manual = event_issue(event)
        issue = GitHub(os.environ.get('GH_TOKEN')).get('issues/' + str(issue_number))
        try:
            eligible(issue, manual)
        except Refused as error:
            if str(error) not in ('NOT_ELIGIBLE', 'AWAITING_INTAKE_APPROVAL'):
                raise
            report_intake_skip(issue_number, str(error))
            return 0
    else:
        issue = load_json(args.issue_json.read_bytes(), MAX_API)
    compressed = None
    if args.bundle:
        need(args.bundle.stat().st_size <= MAX_COMPRESSED, 'COMPRESSED_LIMIT')
        compressed = args.bundle.read_bytes()
    proposal = validate_proposal(prepare(issue, compressed))
    reason = issue_only_reason(proposal)
    if args.event and reason:
        report_intake_skip(issue_number, reason)
        return 0
    write_new(args.output, json_bytes(proposal))
    if args.event:
        with open(os.environ['GITHUB_OUTPUT'], 'a') as output:
            output.write('ready=true\n')
    print(proposal['state'] + ':' + proposal['reason'])
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(prepare_main())
    except (Refused, OSError) as error:
        print('Intake refused: ' + (str(error) if isinstance(error, Refused) else 'LOCAL_IO'))
        raise SystemExit(1)
