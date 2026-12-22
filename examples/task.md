The test `TestParseDate` in `internal/date/parse_test.go` fails for dates before 1970.

1. Find the cause and fix it in `internal/date/parse.go`.
2. Add a regression test for 1969-12-31.
3. Run `go test ./...` and make sure everything passes.
4. Commit with a short message describing the fix.

Do not change any public function signatures.
