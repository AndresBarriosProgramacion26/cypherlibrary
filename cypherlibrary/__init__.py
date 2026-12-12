"""CypherLibrary — the uncensorable library.

Works identified by content hash, signed catalog records, volunteer
nodes that pin the works they choose, gossip sync, local search.
A library no one can burn — as long as someone keeps a copy.
"""

from .bulk import BulkError, BulkItem, BulkPlan, BulkReport, apply_bulk_import, plan_bulk_import
from .bundle import BundleError, export_bundle, import_bundle
from .catalog import (
    CatalogRecord,
    Collection,
    is_valid_collection_id,
    is_valid_series_id,
    record_for_work,
)
from .fetchlist import (
    FetchEntry,
    FetchListError,
    FetchPlan,
    FetchReport,
    apply_fetch_list,
    download_work,
    parse_fetch_list,
)
from .fulltext import FullTextHit, FullTextIndex, FullTextReport
from .health import HOLDING_FRESH_SECONDS
from .epub_text import EpubChapter, EpubText, EpubTextError, extract_epub_text
from .identity import Identity, pseudonym_for, verify_signature
from .keystatements import KeyStatement, revoke_statement, rotate_statement
from .metadata import (
    ExtractedMetadata,
    MetadataError,
    extract_epub_metadata,
    extract_pdf_metadata,
)
from .node import Node, serve_in_thread
from .pdf_text import PdfPage, PdfText, PdfTextError, extract_pdf_text
from .pledges import Pledge, is_valid_pledge_target
from .policy import PinPolicy
from .portmap import Gateway, PortMapError, PortMapping, discover_gateway, map_port, unmap_port
from .peers import (
    DirectoryError,
    DirectoryImportReport,
    PeerAnnouncement,
    PeerDirectory,
    announce,
    import_directory,
    is_public_address,
    is_valid_peer_address,
    parse_directory,
    publish_directory,
    serialize_directory,
)
from .ratelimit import RateLimiter
from .reader import Reader, make_reader_server, serve_reader, serve_reader_in_thread
from .reachability import AddressAssessment, ProbeResult, assess_address, probe_address
from .reading import ReadingEntry, ReadingState
from .search import SearchFilters, search_records
from .socks import ProxyConfig, SocksProxyError, make_proxy_opener, parse_proxy
from .trust import (
    BlocklistError,
    SignedBlocklist,
    TrustList,
    normalize_curator_key,
    parse_blocklist,
    sign_blocklist,
)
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
    "BulkError",
    "BulkItem",
    "BulkPlan",
    "BulkReport",
    "BundleError",
    "EpubChapter",
    "EpubText",
    "EpubTextError",
    "FetchEntry",
    "FetchListError",
    "FetchPlan",
    "FullTextHit",
    "FullTextIndex",
    "FullTextReport",
    "FetchReport",
    "HOLDING_FRESH_SECONDS",
    "ExtractedMetadata",
    "CatalogRecord",
    "Collection",
    "DirectoryError",
    "DirectoryImportReport",
    "DEFAULT_CHUNK_SIZE",
    "Identity",
    "IntegrityError",
    "KeyStatement",
    "Manifest",
    "MetadataError",
    "Node",
    "PeerAnnouncement",
    "PeerDirectory",
    "PdfPage",
    "PdfText",
    "PdfTextError",
    "PinPolicy",
    "Pledge",
    "BlocklistError",
    "SignedBlocklist",
    "TrustList",
    "Gateway",
    "PortMapError",
    "PortMapping",
    "AddressAssessment",
    "ProbeResult",
    "RateLimiter",
    "Reader",
    "ReadingEntry",
    "ReadingState",
    "announce",
    "assess_address",
    "apply_bulk_import",
    "apply_fetch_list",
    "download_work",
    "normalize_curator_key",
    "parse_blocklist",
    "sign_blocklist",
    "parse_directory",
    "parse_proxy",
    "parse_fetch_list",
    "assemble_work",
    "export_bundle",
    "extract_epub_metadata",
    "extract_epub_text",
    "extract_pdf_metadata",
    "extract_pdf_text",
    "import_bundle",
    "import_directory",
    "is_public_address",
    "is_valid_collection_id",
    "is_valid_series_id",
    "is_valid_peer_address",
    "is_valid_pledge_target",
    "is_valid_work_id",
    "make_proxy_opener",
    "make_reader_server",
    "merkle_root",
    "plan_bulk_import",
    "pseudonym_for",
    "probe_address",
    "discover_gateway",
    "map_port",
    "unmap_port",
    "publish_directory",
    "record_for_work",
    "revoke_statement",
    "rotate_statement",
    "ProxyConfig",
    "SearchFilters",
    "SocksProxyError",
    "search_records",
    "serve_in_thread",
    "serve_reader",
    "serialize_directory",
    "serve_reader_in_thread",
    "split_work",
    "verify_signature",
    "work_id_for",
]
