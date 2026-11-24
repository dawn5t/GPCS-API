# Related data for selected parts

`POST /api/export/part-selection/prepare` accepts JSON with `rootPartIDs` and
`relationMode`. The modes are `direct` and `context-expanded`. IDs are positive
integers. The response identifies the requested scope, expected objects and
measurement identities, available detail data, and any local gaps. Each
measurement lists the roots and relationships that selected it. Positions in
`recordScope.sourcePosition` are zero-based. `recordIndex` is the original
one-based detail position or null when the measurement is unavailable.

Every root must be readable. A 200 response can contain gaps in related data
and carries the affected identities in `issues`. `relationshipCoverage`
reports whether the selected relationships were established, including any
gaps in index or structural evidence. A legal unknown measurement value
remains null in the export detail. Related object projection errors are
reported per object.

Clients can send `X-GPCS-Selection-Batches: 1` on the first prepare request.
The usual full response still has the original shape. Larger selections can
return `kind: "batch-plan"` with the data version, scope, expected IDs,
coverage of the index discovery, and the identities and match evidence
grouped by experiment. `directExpected` identifies objects in the direct
scope. Each `experimentEvidence` entry contains `ID`, the indexed
`sourceRecords` estimate (null when unavailable), and `records`. The latter
contains `[sourcePosition, recordID, contextID, methodID, matches]` tuples.
Each match is `[rootPartID, kind, contextID]`.

To retrieve a batch, POST to the same route with the capability header, the
same root IDs and mode, and a `batch` object with `entity`, `ids`, and the
plan's `dataVersion`. The entity is `parts`, `experiments`, `contexts`, or
`methods`. Send unique positive IDs in ascending order. A batch accepts up
to eight experiments or 32 objects of another kind. A `kind: "batch"`
response echoes the scope, version and requested IDs, and provides details
and issues for that batch. `recordScope` is populated for experiment
batches. `coverageIssues` describes gaps in the batch's evidence.

Each request authorizes access to the current dataset. Batch reads verify
the version, the selected relationship counts and the requested membership.
The read lock is released at the end of each batch. Named datasets
reauthorize a negotiated response before sending it. A changed version
returns 409 `selection_source_changed`. Invalid batch shapes or IDs return
422 `invalid_selection_batch`. Discard the aggregate after a failed or
changed selection. Combine all expected objects and record evidence before
using the assembled result.

`GET /api/export/part-selection/version` reads the current data version in the
same request context. The client compares all three fields with the prepared
selection before reusing it or downloading it. The dataset identity is
opaque, the index version covers coordinated repository writes, and the
preferences version identifies the bounded strength display configuration read.
Pause dataset reads during out-of-band edits and rebuild the relationship
index before resuming.

The routes operate on existing datasets. The public default dataset follows
the deployment's read access. Deployments that expose named datasets must
supply a synchronous `PART_SELECTION_READ_AUTHORIZER(request, contextID)`
in API settings. It should validate the deployment's current read authority
for that dataset and return the boolean `True` to allow it. The route uses
one direct canonical subdirectory of the configured resource root and
denies other authorization outcomes. A read-only gateway can allow only
the exact prepare POST alongside its existing GET routes.

The default HTTP limits are 64 KiB per request and 32 MiB per prepared
response, configurable via `PART_SELECTION_REQUEST_BYTES` and
`PART_SELECTION_RESPONSE_BYTES`. The request accepts up to 2,048 root IDs.
`PART_SELECTION_READ_LIMITS` optionally supplies named Core
`SelectionExportLimits` fields. The Core defaults bound selected links and
source records, individual and total file sizes, expanded distribution
entries, estimated measurement projections, and read time. Exact JSON
size is checked in the API. Over-limit requests return a structured 413 or read
deadline 503. Unavailable indexes return 503. Both routes disable HTTP
caching.

The relationship-row count limits the full scope. Source, projection,
response size, and read duration limits apply to each prepare or batch
request. Plan and batch responses report the uncompressed JSON size in
`X-GPCS-Selection-Bytes`. The Web uses that size to cap total preparation at
96 MiB, with up to 128 POST requests and a 120-second overall deadline.

Deploy the matching Core and API before enabling the related-data option
in the updated Web. Use a ready relationship index for the target dataset.
