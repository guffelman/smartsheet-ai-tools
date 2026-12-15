# Collections

A collection is a set of pages (sheets, reports and links) inside a workspace, opened at
`https://app.smartsheet.com/r/collection/{collectionId}`. These are REST calls on
`app.smartsheet.com`. Every call needs the `x-smar-xsrf` header (see the README).

Last verified 2026-11-24. Not in the public API.

## Create a collection

| | |
|---|---|
| Kind | write |
| Safe to repeat | no. Each call creates another collection. |

```
POST /2.0/solutions/collections
```

| Field | Type | Required | Description |
|---|---|---|---|
| `solutionId` | string | yes | Web app workspace ID, as a string |
| `name` | string | yes | The web app sends `Untitled collection` and renames afterwards |

Response, 201:

```json
{"collectionId": "01aaaaaaaaaaaaaaaaaaaaaaaa"}
```

## Get a collection

| | |
|---|---|
| Kind | read |

```
GET /2.0/solutions/collections/{collectionId}
```

| Field | Type | Description |
|---|---|---|
| `id`, `name` | string | The collection |
| `solutionDetails` | object | The workspace: `id` (web app workspace ID), `name`, `accessLevel`, `permissions` |
| `accessLevel`, `permissions` | string, array | The signed-in user's access to the collection, for example `ADMIN` |
| `pages` | array | See Add pages for the page fields |
| `collections` | array | Empty in every reply seen |

## Rename a collection

| | |
|---|---|
| Kind | write |
| Safe to repeat | yes |

```
PATCH /2.0/solutions/collections/{collectionId}
```

Seen when the name was edited in the web app, reply 200. The body was not examined; it is
expected to be `{"name": "..."}`. Confirm before relying on it.

## Add pages

| | |
|---|---|
| Kind | write |
| Safe to repeat | not tested. Check the collection's pages first. |

```
POST /2.0/solutions/collections/{collectionId}/pages
```

| Field | Type | Required | Description |
|---|---|---|---|
| `pages` | array | yes | One entry per page to add |
| `pages[].name` | string | yes | Shown in the collection |
| `pages[].maskedObjectId` | integer | yes | The **public API** ID of the sheet or report |
| `pages[].assetType` | string | yes | `SHEET` or `REPORT` (both verified) |
| `pages[].type` | string | yes | `ASSET` |

Response, 201:

```json
{"pages": [{"id": "01bbbbbbbbbbbbbbbbbbbbbbbb", "name": "Test Tracker", "type": "SHEET",
            "unmaskedObjectId": "1000000000001", "permissionLevel": "VIEWER", "sortOrder": 100.0}]}
```

`unmaskedObjectId` is the web app ID of the asset, so this reply also converts a public ID.

## Add a link page

| | |
|---|---|
| Kind | write |
| Safe to repeat | no. A repeat adds a second page with the same link. |

```
POST /2.0/solutions/collections/{collectionId}/pages
```

Same route as Add pages, with a different page shape:

| Field | Type | Required | Description |
|---|---|---|---|
| `pages[].name` | string | yes | Shown in the collection |
| `pages[].url` | string | yes | The link, for example a form URL with a query string |
| `pages[].type` | string | yes | `WWW` |

The web app first posts `{"links": ["<url>"]}` to `.../pages/validateLinks`, which replies
`{"valid": [...], "invalidUrl": [...]}`. The add works without that step.

Response, 201: the page with `id`, `type: "WWW"`, `url`, `permissionLevel` and `sortOrder`.

## Delete a collection

| | |
|---|---|
| Kind | write |
| Safe to repeat | no. The collection cannot be recovered. |

```
DELETE /2.0/solutions/collections/{collectionId}
```

Reply 204 with no body. The sheets and reports on its pages are not deleted.

## Notes

- Pages keep the order they were added in (`sortOrder` rises by 100). Reordering is not captured,
  so add pages in the order they should appear.


- Everyone who is a member of the workspace gets the collection automatically. A new page has
  `permissionLevel: VIEWER`. The web app says permissions can be changed later in the workspace
  panel; that call is not captured.
- Removing a page and reordering are not captured.
- The web app finds assets to add with `POST /3.0-alpha/search/v1/sheetpickersearch`. It is not
  needed when the public ID is already known.
