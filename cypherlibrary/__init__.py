"""CypherLibrary — the uncensorable library.

Works identified by content hash, signed catalog records, volunteer
nodes that pin the works they choose, gossip sync, local search.
A library no one can burn — as long as someone keeps a copy.
"""

from .catalog import CatalogRecord, Collection, record_for_work
from .identity import Identity, pseudonym_for, verify_signature
from .node import Node, serve_in_thread
from .peers import (
    PeerAnnouncement,
    PeerDirectory,
    announce,
    is_public_address,
    is_valid_peer_address,
    publish_directory,
)
from .reader import Reader, make_reader_server, serve_reader, serve_reader_in_thread
from .search import search_records
from .work import (
    DEFAULT_CHUNK_SIZE,
    IntegrityError,
    Manifest,
    assemble_work,
    is_valid_work_id,
    merkle_root,
    split_work,
    work_id_for,
)

__version__ = "0.1.0"

__all__ = [
    "CatalogRecord",
    "Collection",
    "DEFAULT_CHUNK_SIZE",
    "Identity",
    "IntegrityError",
    "Manifest",
    "Node",
    "PeerAnnouncement",
    "PeerDirectory",
    "Reader",
    "announce",
    "assemble_work",
    "is_public_address",
    "is_valid_peer_address",
    "is_valid_work_id",
    "make_reader_server",
    "merkle_root",
    "pseudonym_for",
    "publish_directory",
    "record_for_work",
    "search_records",
    "serve_in_thread",
    "serve_reader",
    "serve_reader_in_thread",
    "split_work",
    "verify_signature",
    "work_id_for",
]
