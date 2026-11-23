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

Deploy the matching Core and API before enabling the related-data option
in the updated Web. Use a ready relationship index for the target dataset.
