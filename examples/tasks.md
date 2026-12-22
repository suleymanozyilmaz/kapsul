# Example backlog for `kapsul queue examples/tasks.md`

Every `## ` heading is one task. Optional `labels:` and `id:` lines may follow the heading.
Priority comes from labels (p0 > critical > p1 > high > p2 > medium > p3 > low); routing from [[routes]].

## Empty password returns a 500
labels: bug, p1
id: empty-password

Logging in with an empty password returns HTTP 500 and a stack trace.
Expected: 400 with the message "password is required". Add a test.

## Add CSV export to the report page
labels: feature, p2

The report page should offer "Download CSV" with the same columns as the table.

## Move session storage to Redis
labels: architecture, p1

Needs a design decision: routed to Claude by the default rules.
