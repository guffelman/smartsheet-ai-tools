# Forms

A form belongs to a sheet. These are REST calls on `app.smartsheet.com` with the `x-smar-xsrf`
header (see the README). `gridId` is the web app sheet ID.

Last verified 2026-11-24. Not in the public API.

## List a sheet's forms

| | |
|---|---|
| Kind | read |

```
GET /2.0/grids/{gridId}/forms
```

## Create a form

| | |
|---|---|
| Kind | write |
| Safe to repeat | no. Each call creates another form. |

```
POST /2.0/grids/{gridId}/forms
```

Body: `{}`. Response, 201:

| Field | Type | Description |
|---|---|---|
| `formId` | string | The form's ID |
| `title` | string | Starts as the sheet name |
| `publishUrl` | string | The live form link, `https://app.smartsheet.com/b/form/<key>` |
| `status` | string | `ACTIVE` |
| `createRowLocation` | string | `bottom` |

The new form is live at once, open to anyone with the link, and carries every non-system
column of the sheet as a field. Change its access and fields before sharing the link.

## Get a form

| | |
|---|---|
| Kind | read |

```
GET /2.0/grids/{gridId}/forms/{formId}
```

Returns the form's settings: `name`, `title`, `publishUrl`, `publishKey`, `status`,
`accessType` (`ANONYMOUS` on a new form), `showCaptcha`, `rowLocation`, `confirmation`, `theme`,
`stats.submissionCount`. It does not return the fields.

## Change form settings

```
PATCH /2.0/grids/{gridId}/forms/{formId}
```

Seen when the form builder saved a change to "Require Smartsheet login", reply 200. The body
was not examined. A `PUT` on the same route returned 501.

## Fields

Not available on these routes. The form builder loads and saves fields through the older form
actions `fa_loadGridForm` and `fa_saveGridForm` on `/b/home`, which use the web app's
record-sync format. Until that is worked out, fields are edited in the form builder: remove a
field, mark it Hidden or Required, set a default, add logic.

## One sheet, several forms

A sheet can carry more than one form, each with its own link. To make one intake sheet serve
several teams, give each team its own form and set that form's Team field to Hidden with
the team as its Default Value in the form builder. The value then travels with the form, not
with the link.

A `?<Field title>=<value>` query string on a form link is the other documented way to pre-fill a
field. It was not proven in testing, and it is lost if someone shortens the link.

## Notes

- The form page did not render in a headless browser, so a submission could not be scripted.
  Test a form by submitting it in a normal browser.
- In the form builder, clicking a field and typing in "Title" changes that field's label, not
  the form's title. The form title is the rich-text box shown when the title block is selected.
