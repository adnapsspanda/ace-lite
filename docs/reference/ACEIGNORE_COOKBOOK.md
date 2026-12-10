# `.aceignore` Cookbook

`.aceignore` uses gitignore-like glob patterns (matched against repo-relative POSIX paths) to exclude low-signal files from indexing.

## `.gitignore` is read first

The indexer applies `.gitignore` and then `.aceignore`, in that order. You do **not**
need to copy paths that git already ignores -- `target/`, `node_modules/`, `dist/`
and friends are excluded automatically.

`.aceignore` is applied last so it can widen or narrow what git excludes:

```gitignore
# .gitignore says: build/
# Re-include a directory git ignores, without touching .gitignore:
!build/generated_schema.ts
```

Editing either file invalidates the index cache, so a changed ignore list takes
effect on the next run instead of silently serving a stale index.

**When to reach for `.aceignore`:** only for exclusions that are specific to
retrieval quality (generated bindings, vendored contract libraries, one-off
scratch scripts) rather than to version control.

## Go (protobuf + generated + vendor)

```gitignore
*.pb.go
*_generated.go
*_gen.go
mock_*.go
*_mock.go
vendor/
testdata/
pkg/contract/
```

## Node / TypeScript (deps + build)

```gitignore
node_modules/
dist/
build/
.next/
.turbo/
coverage/
```

## Solidity Monorepo (Foundry or hybrid Hardhat/Foundry)

```gitignore
artifacts/
broadcast/
cache/
coverage/
out/
typechain/
lib/**
!lib/**/*.sol
node_modules/**
!node_modules/**/*.sol
```

## Java (build + deps)

```gitignore
target/
.gradle/
build/
```

## Rust (build)

```gitignore
target/
```

## Python (venv + caches)

```gitignore
.venv/
venv/
__pycache__/
.pytest_cache/
```
