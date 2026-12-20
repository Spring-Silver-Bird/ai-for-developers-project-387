import assert from "node:assert/strict"
import { mkdtemp, readFile, rmdir, unlink, writeFile } from "node:fs/promises"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { after, test } from "node:test"
import { pathToFileURL } from "node:url"

const source = await readFile(new URL("../tools/create_audit_issue.js", import.meta.url), "utf8")
const directory = await mkdtemp(join(tmpdir(), "audit-tool-tests-"))
const modulePath = join(directory, "create-audit-issue.mjs")
await writeFile(modulePath, source)
after(async () => {
  await unlink(modulePath)
  await rmdir(directory)
})
let sequence = 0

async function freshTool() {
  sequence += 1
  return (await import(`${pathToFileURL(modulePath).href}?run=${sequence}`)).default
}

const body = `## Finding
SEVERITY: minor
FILE: calendar_store.py:1
CONDITION: custom booking
IMPACT: wrong response
EVIDENCE: contract and response
## Suggested next step
Correct the response.`

test("new finding stores a problem-specific identity", async () => {
  process.env.GITHUB_REPOSITORY = "owner/repo"
  process.env.GH_TOKEN = "test-token"
  let created
  globalThis.fetch = async (url, options = {}) => {
    if (options.method === "POST") {
      created = JSON.parse(options.body)
      return new Response(JSON.stringify({ number: 10, html_url: "https://github.com/owner/repo/issues/10" }), {
        status: 201,
      })
    }
    return new Response("[]", { status: 200 })
  }
  const tool = await freshTool()
  const result = JSON.parse(await tool.execute({
    fingerprint: "audit-contract-drift-calendar-store-py",
    finding_id: "custom-booking-null-event-type",
    title: "Unexpected null",
    body,
  }))
  assert.equal(result.status, "created")
  assert.match(created.body, /<!-- audit-finding-v2: audit-v2-contract-drift-custom-booking-null-event-type -->/)
})

test("finding identity is required and bounded", async () => {
  process.env.GITHUB_REPOSITORY = "owner/repo"
  process.env.GH_TOKEN = "test-token"
  globalThis.fetch = async () => { throw new Error("GitHub must not be called") }
  const tool = await freshTool()
  const args = { fingerprint: "audit-contract-drift-calendar-store-py", title: "Unexpected null", body }
  await assert.rejects(() => tool.execute(args), /finding_id/)
  await assert.rejects(() => tool.execute({ ...args, finding_id: null }), /finding_id/)
  await assert.rejects(() => tool.execute({ ...args, finding_id: "a".repeat(81) }), /finding_id/)
})

test("the original training issue continues to deduplicate without regression handling", async () => {
  process.env.GITHUB_REPOSITORY = "owner/repo"
  process.env.GH_TOKEN = "test-token"
  process.env.TRAINING = "true"
  globalThis.fetch = async (url, options = {}) => {
    assert.notEqual(options.method, "POST")
    return new Response(JSON.stringify([{
      number: 12, state: "closed", user: { login: "github-actions[bot]" }, title: "[audit][training][audit-training-manual] training",
      body: "<!-- audit-fingerprint: audit-training-manual -->", html_url: "https://github.com/owner/repo/issues/12",
    }]), { status: 200 })
  }
  const tool = await freshTool()
  try {
    const result = JSON.parse(await tool.execute({
      fingerprint: "audit-training-manual", finding_id: "training-manual",
      title: "Учебная задача: пример", body: "## Training task\nEducational only.",
    }))
    assert.equal(result.status, "existing")
    assert.equal(result.issue, 12)
  } finally {
    delete process.env.TRAINING
  }
})

test("sandbox regression training creates a clearly marked educational issue", async () => {
  process.env.GITHUB_REPOSITORY = "Spring-Silver-Bird/calendar-audit-sandbox"
  process.env.GITHUB_EVENT_NAME = "workflow_dispatch"
  process.env.TRAINING = "true"
  process.env.GH_TOKEN = "test-token"
  let created
  globalThis.fetch = async (url, options = {}) => {
    if (options.method === "POST") {
      created = JSON.parse(options.body)
      return new Response(JSON.stringify({ number: 12, html_url: "https://github.com/x/y/issues/12" }), { status: 201 })
    }
    return new Response("[]", { status: 200 })
  }
  const tool = await freshTool()
  try {
    const result = JSON.parse(await tool.execute({
      fingerprint: "audit-test-gap-sandbox-regression-fixture", finding_id: "sandbox-regression-demo",
      title: "Учебная задача: пример", body: "## Training task\nEducational only.",
    }))
    assert.equal(result.status, "created")
    assert.match(created.title, /\[training\]/)
    assert.match(created.body, /TRAINING ONLY/)
    assert.match(created.body, /audit-finding-v2/)
  } finally {
    delete process.env.TRAINING
    delete process.env.GITHUB_EVENT_NAME
  }
})

test("sandbox training rejects ordinary finding fingerprints before contacting GitHub", async () => {
  process.env.GITHUB_REPOSITORY = "Spring-Silver-Bird/calendar-audit-sandbox"
  process.env.GITHUB_EVENT_NAME = "workflow_dispatch"
  process.env.TRAINING = "true"
  process.env.GH_TOKEN = "test-token"
  globalThis.fetch = async () => { throw new Error("GitHub must not be called") }
  const tool = await freshTool()
  try {
    await assert.rejects(() => tool.execute({
      fingerprint: "audit-contract-drift-example", finding_id: "example",
      title: "Example", body: "## Finding\nSEVERITY: minor\nFILE: example\nCONDITION: x\nIMPACT: x\nEVIDENCE: x",
    }), /sandbox training/)
  } finally {
    delete process.env.TRAINING
    delete process.env.GITHUB_EVENT_NAME
  }
})

test("reserved sandbox training cannot create issues in another repository", async () => {
  process.env.GITHUB_REPOSITORY = "owner/repo"
  process.env.GITHUB_EVENT_NAME = "workflow_dispatch"
  process.env.TRAINING = "true"
  process.env.GH_TOKEN = "test-token"
  globalThis.fetch = async () => { throw new Error("GitHub must not be called") }
  const tool = await freshTool()
  try {
    await assert.rejects(() => tool.execute({
      fingerprint: "audit-test-gap-sandbox-regression-fixture", finding_id: "sandbox-regression-demo",
      title: "Учебная задача", body: "## Training task\nEducational only.",
    }), /sandbox/)
  } finally {
    delete process.env.TRAINING
    delete process.env.GITHUB_EVENT_NAME
  }
})

test("sandbox training regression retains training and regression markers", async () => {
  const repo = "Spring-Silver-Bird/calendar-audit-sandbox"
  process.env.GITHUB_REPOSITORY = repo
  process.env.GITHUB_EVENT_NAME = "workflow_dispatch"
  process.env.TRAINING = "true"
  process.env.GH_TOKEN = "test-token"
  process.env.GITHUB_SHA = "b".repeat(40)
  process.env.GITHUB_SERVER_URL = "https://github.com"
  process.env.GITHUB_RUN_ID = "123"
  let created
  globalThis.fetch = async (url, options = {}) => {
    if (url.endsWith("/graphql")) {
      return new Response(JSON.stringify({ data: { repository: { issue: {
        state: "CLOSED", timelineItems: { nodes: [{ __typename: "ClosedEvent", closer: {
          __typename: "PullRequest", number: 8, url: `https://github.com/${repo}/pull/8`,
          merged: true, mergedAt: "2026-01-01T00:00:00Z", mergeCommit: { oid: "a".repeat(40) },
          repository: { nameWithOwner: repo },
        } }] },
      } } } }), { status: 200 })
    }
    if (url.includes("/compare/")) return new Response(JSON.stringify({ status: "ahead" }), { status: 200 })
    if (options.method === "POST") {
      created = JSON.parse(options.body)
      return new Response(JSON.stringify({ number: 11, html_url: `https://github.com/${repo}/issues/11` }), { status: 201 })
    }
    return new Response(JSON.stringify([{
      number: 10, state: "closed", user: { login: "github-actions[bot]" }, title: "original",
      body: "<!-- audit-finding-v2: audit-v2-test-gap-sandbox-regression-demo -->",
      html_url: `https://github.com/${repo}/issues/10`,
    }]), { status: 200 })
  }
  const tool = await freshTool()
  try {
    const result = JSON.parse(await tool.execute({
      fingerprint: "audit-test-gap-sandbox-regression-fixture", finding_id: "sandbox-regression-demo",
      title: "Учебная задача: пример", body: "## Training task\nEducational only.",
    }))
    assert.equal(result.status, "regression")
    assert.match(created.title, /\[training\]\[regression\]/)
    assert.match(created.body, /TRAINING ONLY/)
    assert.match(created.body, new RegExp(`${repo}/issues/10`))
    assert.match(created.body, new RegExp(`${repo}/pull/8`))
  } finally {
    delete process.env.TRAINING
    delete process.env.GITHUB_EVENT_NAME
  }
})

test("different problems in one file do not collapse into the same issue", async () => {
  process.env.GITHUB_REPOSITORY = "owner/repo"
  process.env.GH_TOKEN = "test-token"
  let posts = 0
  globalThis.fetch = async (url, options = {}) => {
    if (options.method === "POST") {
      posts += 1
      return new Response(JSON.stringify({ number: 11, html_url: "https://github.com/owner/repo/issues/11" }), {
        status: 201,
      })
    }
    return new Response(JSON.stringify([{
      number: 10,
      state: "open",
      user: { login: "github-actions[bot]" },
      title: "[audit][audit-contract-drift-calendar-store-py] another problem",
      body: "<!-- audit-finding-v2: audit-v2-contract-drift-different-problem -->",
      html_url: "https://github.com/owner/repo/issues/10",
    }]), { status: 200 })
  }
  const tool = await freshTool()
  const result = JSON.parse(await tool.execute({
    fingerprint: "audit-contract-drift-calendar-store-py",
    finding_id: "custom-booking-null-event-type",
    title: "Unexpected null",
    body,
  }))
  assert.equal(result.status, "created")
  assert.equal(posts, 1)
})

test("known legacy finding resolves to its original open issue", async () => {
  process.env.GITHUB_REPOSITORY = "Spring-Silver-Bird/ai-for-developers-project-387"
  process.env.GH_TOKEN = "test-token"
  globalThis.fetch = async (url, options = {}) => {
    assert.notEqual(options.method, "POST", "an existing issue must not be recreated")
    return new Response(JSON.stringify([{
      number: 45,
      state: "open",
      user: { login: "github-actions[bot]" },
      title: "[audit][audit-contract-drift-python-project-386-python-project-386-ca] old",
      body: "<!-- audit-fingerprint: audit-contract-drift-python-project-386-python-project-386-ca -->",
      html_url: "https://github.com/Spring-Silver-Bird/ai-for-developers-project-387/issues/45",
    }]), { status: 200 })
  }
  const tool = await freshTool()
  const result = JSON.parse(await tool.execute({
    fingerprint: "audit-contract-drift-python-project-386-python-project-386-ca",
    finding_id: "custom-booking-null-event-type",
    title: "Unexpected null",
    body,
  }))
  assert.equal(result.status, "existing")
  assert.equal(result.issue, 45)
})

test("legacy issue 47 resolves to its original open issue", async () => {
  process.env.GITHUB_REPOSITORY = "Spring-Silver-Bird/ai-for-developers-project-387"
  process.env.GH_TOKEN = "test-token"
  globalThis.fetch = async (url, options = {}) => {
    assert.notEqual(options.method, "POST", "an existing issue must not be recreated")
    return new Response(JSON.stringify([{
      number: 47, state: "open", user: { login: "github-actions[bot]" },
      title: "[audit][audit-contract-drift-python-project-386-python-project-386-vi] old",
      body: "<!-- audit-fingerprint: audit-contract-drift-python-project-386-python-project-386-vi -->",
      html_url: "https://github.com/Spring-Silver-Bird/ai-for-developers-project-387/issues/47",
    }]), { status: 200 })
  }
  const tool = await freshTool()
  const result = JSON.parse(await tool.execute({
    fingerprint: "audit-contract-drift-python-project-386-python-project-386-vi",
    finding_id: "invalid-event-type-with-custom-booking",
    title: "Invalid event type",
    body,
  }))
  assert.equal(result.status, "existing")
  assert.equal(result.issue, 47)
})

test("known legacy finding remains identifiable if the source path changes", async () => {
  process.env.GITHUB_REPOSITORY = "Spring-Silver-Bird/ai-for-developers-project-387"
  process.env.GH_TOKEN = "test-token"
  globalThis.fetch = async (url, options = {}) => {
    assert.notEqual(options.method, "POST", "an existing issue must not be recreated")
    return new Response(JSON.stringify([{
      number: 45,
      state: "open",
      user: { login: "github-actions[bot]" },
      title: "[audit][audit-contract-drift-python-project-386-python-project-386-ca] old",
      body: "<!-- audit-fingerprint: audit-contract-drift-python-project-386-python-project-386-ca -->",
      html_url: "https://github.com/Spring-Silver-Bird/ai-for-developers-project-387/issues/45",
    }]), { status: 200 })
  }
  const tool = await freshTool()
  const result = JSON.parse(await tool.execute({
    fingerprint: "audit-contract-drift-new-path-py",
    finding_id: "custom-booking-null-event-type",
    title: "Unexpected null",
    body,
  }))
  assert.equal(result.status, "existing")
  assert.equal(result.issue, 45)
})

test("a mismatched identity for a known legacy fingerprint requires human review", async () => {
  process.env.GITHUB_REPOSITORY = "Spring-Silver-Bird/ai-for-developers-project-387"
  process.env.GH_TOKEN = "test-token"
  let posts = 0
  globalThis.fetch = async (url, options = {}) => {
    if (options.method === "POST") posts += 1
    return new Response(JSON.stringify([{
      number: 45, state: "open", user: { login: "github-actions[bot]" },
      title: "[audit][audit-contract-drift-python-project-386-python-project-386-ca] old",
      body: "<!-- audit-fingerprint: audit-contract-drift-python-project-386-python-project-386-ca -->",
      html_url: "https://github.com/Spring-Silver-Bird/ai-for-developers-project-387/issues/45",
    }]), { status: 200 })
  }
  const tool = await freshTool()
  await assert.rejects(() => tool.execute({
    fingerprint: "audit-contract-drift-python-project-386-python-project-386-ca",
    finding_id: "some-other-problem", title: "Potential finding", body,
  }), /requires human review/)
  assert.equal(posts, 0)
})

test("an unmapped legacy match requires review instead of suppressing a new problem", async () => {
  process.env.GITHUB_REPOSITORY = "owner/repo"
  process.env.GH_TOKEN = "test-token"
  globalThis.fetch = async (url, options = {}) => {
    assert.notEqual(options.method, "POST")
    return new Response(JSON.stringify([{
      number: 10, state: "open", user: { login: "github-actions[bot]" }, title: "[audit][audit-contract-drift-calendar-store-py] old",
      body: "<!-- audit-fingerprint: audit-contract-drift-calendar-store-py -->",
      html_url: "https://github.com/owner/repo/issues/10",
    }]), { status: 200 })
  }
  const tool = await freshTool()
  await assert.rejects(() => tool.execute({
    fingerprint: "audit-contract-drift-calendar-store-py",
    finding_id: "different-problem",
    title: "Potential new problem",
    body,
  }), /requires human review/)
})

test("GitHub errors never result in an issue creation", async () => {
  process.env.GITHUB_REPOSITORY = "owner/repo"
  process.env.GH_TOKEN = "test-token"
  let posts = 0
  globalThis.fetch = async (url, options = {}) => {
    if (options.method === "POST") posts += 1
    return new Response(JSON.stringify({ message: "unavailable" }), { status: 503 })
  }
  const tool = await freshTool()
  await assert.rejects(() => tool.execute({
    fingerprint: "audit-contract-drift-calendar-store-py",
    finding_id: "different-problem",
    title: "Potential new problem",
    body,
  }), /GitHub API 503/)
  assert.equal(posts, 0)
})

test("an untrusted issue cannot impersonate an audit finding", async () => {
  process.env.GITHUB_REPOSITORY = "owner/repo"
  process.env.GH_TOKEN = "test-token"
  globalThis.fetch = async (url, options = {}) => {
    assert.notEqual(options.method, "POST")
    return new Response(JSON.stringify([{
      number: 10, state: "open", title: "fake", user: { login: "untrusted" },
      body: "<!-- audit-finding-v2: audit-v2-contract-drift-custom-booking-null-event-type -->",
      html_url: "https://github.com/owner/repo/issues/10",
    }]), { status: 200 })
  }
  const tool = await freshTool()
  await assert.rejects(() => tool.execute({
    fingerprint: "audit-contract-drift-calendar-store-py",
    finding_id: "custom-booking-null-event-type",
    title: "Unexpected null",
    body,
  }), /human review/)
})

test("closed issue without confirmed fixing PR requires human review", async () => {
  process.env.GITHUB_REPOSITORY = "owner/repo"
  process.env.GH_TOKEN = "test-token"
  globalThis.fetch = async (url, options = {}) => {
    if (url.endsWith("/graphql")) {
      return new Response(JSON.stringify({ data: { repository: { issue: {
        state: "CLOSED", timelineItems: { nodes: [{ __typename: "ClosedEvent", closer: null }] },
      } } } }), { status: 200 })
    }
    assert.notEqual(options.method, "POST", "an unconfirmed regression must not create an issue")
    return new Response(JSON.stringify([{
      number: 10,
      state: "closed",
      user: { login: "github-actions[bot]" },
      title: "[audit][audit-contract-drift-calendar-store-py] old",
      body: "<!-- audit-finding-v2: audit-v2-contract-drift-custom-booking-null-event-type -->",
      html_url: "https://github.com/owner/repo/issues/10",
    }]), { status: 200 })
  }
  const tool = await freshTool()
  const result = JSON.parse(await tool.execute({
    fingerprint: "audit-contract-drift-calendar-store-py",
    finding_id: "custom-booking-null-event-type",
    title: "Unexpected null",
    body,
  }))
  assert.equal(result.status, "needs_review")
  assert.equal(result.issue, 10)
})

test("incomplete GraphQL issue history fails closed", async () => {
  process.env.GITHUB_REPOSITORY = "owner/repo"
  process.env.GH_TOKEN = "test-token"
  let issuePosts = 0
  globalThis.fetch = async (url, options = {}) => {
    if (url.endsWith("/graphql")) {
      return new Response(JSON.stringify({ errors: [{ message: "permission denied" }], data: null }), { status: 200 })
    }
    if (options.method === "POST") issuePosts += 1
    return new Response(JSON.stringify([{
      number: 10, state: "closed", user: { login: "github-actions[bot]" }, title: "original",
      body: "<!-- audit-finding-v2: audit-v2-contract-drift-custom-booking-null-event-type -->",
      html_url: "https://github.com/owner/repo/issues/10",
    }]), { status: 200 })
  }
  const tool = await freshTool()
  await assert.rejects(() => tool.execute({
    fingerprint: "audit-contract-drift-calendar-store-py",
    finding_id: "custom-booking-null-event-type", title: "Unexpected null", body,
  }), /cannot verify closed issue history/)
  assert.equal(issuePosts, 0)
})

for (const [label, closer] of [
  ["unmerged PR", { __typename: "PullRequest", number: 8, merged: false, repository: { nameWithOwner: "owner/repo" } }],
  ["PR from another repository", { __typename: "PullRequest", number: 8, merged: true, repository: { nameWithOwner: "other/repo" } }],
]) {
  test(`${label} is not a confirmed fixing PR`, async () => {
    process.env.GITHUB_REPOSITORY = "owner/repo"
    process.env.GH_TOKEN = "test-token"
    globalThis.fetch = async (url, options = {}) => {
      if (url.endsWith("/graphql")) {
        return new Response(JSON.stringify({ data: { repository: { issue: {
          state: "CLOSED", timelineItems: { nodes: [{ __typename: "ClosedEvent", closer }] },
        } } } }), { status: 200 })
      }
      assert.notEqual(options.method, "POST", "an unconfirmed regression must not create an issue")
      return new Response(JSON.stringify([{
        number: 10, state: "closed", user: { login: "github-actions[bot]" }, title: "original",
        body: "<!-- audit-finding-v2: audit-v2-contract-drift-custom-booking-null-event-type -->",
        html_url: "https://github.com/owner/repo/issues/10",
      }]), { status: 200 })
    }
    const tool = await freshTool()
    const result = JSON.parse(await tool.execute({
      fingerprint: "audit-contract-drift-calendar-store-py",
      finding_id: "custom-booking-null-event-type", title: "Unexpected null", body,
    }))
    assert.equal(result.status, "needs_review")
  })
}

test("confirmed regression creates an issue linked to the closed issue and fixing PR", async () => {
  process.env.GITHUB_REPOSITORY = "owner/repo"
  process.env.GH_TOKEN = "test-token"
  process.env.GITHUB_SERVER_URL = "https://github.com"
  process.env.GITHUB_RUN_ID = "123"
  process.env.GITHUB_SHA = "b".repeat(40)
  let created
  globalThis.fetch = async (url, options = {}) => {
    if (url.includes("/compare/")) return new Response(JSON.stringify({ status: "ahead" }), { status: 200 })
    if (url.endsWith("/graphql")) {
      return new Response(JSON.stringify({ data: { repository: { issue: {
        state: "CLOSED", timelineItems: { nodes: [{ __typename: "ClosedEvent", closer: {
          __typename: "PullRequest", number: 8, url: "https://github.com/owner/repo/pull/8",
          merged: true, mergedAt: "2026-01-01T00:00:00Z", mergeCommit: { oid: "a".repeat(40) },
          repository: { nameWithOwner: "owner/repo" },
        } }] },
      } } } }), { status: 200 })
    }
    if (options.method === "POST") {
      created = JSON.parse(options.body)
      return new Response(JSON.stringify({ number: 11, html_url: "https://github.com/owner/repo/issues/11" }), {
        status: 201,
      })
    }
    return new Response(JSON.stringify([{
      number: 10, state: "closed", user: { login: "github-actions[bot]" }, closed_at: "2026-01-01T00:00:01Z",
      title: "[audit][audit-contract-drift-calendar-store-py] old",
      body: "<!-- audit-finding-v2: audit-v2-contract-drift-custom-booking-null-event-type -->",
      html_url: "https://github.com/owner/repo/issues/10",
    }]), { status: 200 })
  }
  const tool = await freshTool()
  const result = JSON.parse(await tool.execute({
    fingerprint: "audit-contract-drift-calendar-store-py",
    finding_id: "custom-booking-null-event-type",
    title: "Unexpected null",
    body,
  }))
  assert.equal(result.status, "regression")
  assert.match(created.title, /\[regression\]/)
  assert.match(created.body, /https:\/\/github\.com\/owner\/repo\/issues\/10/)
  assert.match(created.body, /https:\/\/github\.com\/owner\/repo\/pull\/8/)
  assert.match(created.body, /https:\/\/github\.com\/owner\/repo\/actions\/runs\/123/)
  assert.match(created.body, new RegExp(`Audited commit: ${"b".repeat(40)}`))
  assert.match(created.body, /EVIDENCE: contract and response/)
})

test("a merged PR not present in the audited commit is not a confirmed regression", async () => {
  process.env.GITHUB_REPOSITORY = "owner/repo"
  process.env.GH_TOKEN = "test-token"
  process.env.GITHUB_SHA = "b".repeat(40)
  globalThis.fetch = async (url, options = {}) => {
    if (url.endsWith("/graphql")) {
      return new Response(JSON.stringify({ data: { repository: { issue: {
        state: "CLOSED", timelineItems: { nodes: [{ __typename: "ClosedEvent", closer: {
          __typename: "PullRequest", number: 8, url: "https://github.com/owner/repo/pull/8",
          merged: true, mergedAt: "2026-01-01T00:00:00Z", mergeCommit: { oid: "a".repeat(40) },
          repository: { nameWithOwner: "owner/repo" },
        } }] },
      } } } }), { status: 200 })
    }
    if (url.includes("/compare/")) return new Response(JSON.stringify({ status: "diverged" }), { status: 200 })
    assert.notEqual(options.method, "POST", "an unconfirmed regression must not create an issue")
    return new Response(JSON.stringify([{
      number: 10, state: "closed", user: { login: "github-actions[bot]" }, title: "original",
      body: "<!-- audit-finding-v2: audit-v2-contract-drift-custom-booking-null-event-type -->",
      html_url: "https://github.com/owner/repo/issues/10",
    }]), { status: 200 })
  }
  const tool = await freshTool()
  const result = JSON.parse(await tool.execute({
    fingerprint: "audit-contract-drift-calendar-store-py",
    finding_id: "custom-booking-null-event-type",
    title: "Unexpected null",
    body,
  }))
  assert.equal(result.status, "needs_review")
})

test("an open regression is reused even when the closed original is listed first", async () => {
  process.env.GITHUB_REPOSITORY = "owner/repo"
  process.env.GH_TOKEN = "test-token"
  globalThis.fetch = async (url, options = {}) => {
    assert.notEqual(options.method, "POST", "existing regression must not create another issue")
    const marker = "<!-- audit-finding-v2: audit-v2-contract-drift-custom-booking-null-event-type -->"
    return new Response(JSON.stringify([
      { number: 10, state: "closed", user: { login: "github-actions[bot]" }, title: "original", body: marker, html_url: "https://github.com/owner/repo/issues/10" },
      { number: 11, state: "open", user: { login: "github-actions[bot]" }, title: "regression", body: marker, html_url: "https://github.com/owner/repo/issues/11" },
    ]), { status: 200 })
  }
  const tool = await freshTool()
  const result = JSON.parse(await tool.execute({
    fingerprint: "audit-contract-drift-calendar-store-py",
    finding_id: "custom-booking-null-event-type",
    title: "Unexpected null",
    body,
  }))
  assert.equal(result.status, "existing")
  assert.equal(result.issue, 11)
})

test("a later fix is used for a later regression cycle", async () => {
  process.env.GITHUB_REPOSITORY = "owner/repo"
  process.env.GH_TOKEN = "test-token"
  process.env.GITHUB_SHA = "b".repeat(40)
  process.env.GITHUB_SERVER_URL = "https://github.com"
  process.env.GITHUB_RUN_ID = "123"
  let created
  globalThis.fetch = async (url, options = {}) => {
    if (url.endsWith("/graphql")) {
      assert.equal(JSON.parse(options.body).variables.number, 11)
      return new Response(JSON.stringify({ data: { repository: { issue: {
        state: "CLOSED", timelineItems: { nodes: [{ __typename: "ClosedEvent", closer: {
          __typename: "PullRequest", number: 9, url: "https://github.com/owner/repo/pull/9",
          merged: true, mergedAt: "2026-02-01T00:00:00Z", mergeCommit: { oid: "a".repeat(40) },
          repository: { nameWithOwner: "owner/repo" },
        } }] },
      } } } }), { status: 200 })
    }
    if (url.includes("/compare/")) return new Response(JSON.stringify({ status: "ahead" }), { status: 200 })
    if (options.method === "POST") {
      created = JSON.parse(options.body)
      return new Response(JSON.stringify({ number: 12, html_url: "https://github.com/owner/repo/issues/12" }), { status: 201 })
    }
    const marker = "<!-- audit-finding-v2: audit-v2-contract-drift-custom-booking-null-event-type -->"
    return new Response(JSON.stringify([
      { number: 10, state: "closed", user: { login: "github-actions[bot]" }, closed_at: "2026-01-01T00:00:00Z", title: "original", body: marker, html_url: "https://github.com/owner/repo/issues/10" },
      { number: 11, state: "closed", user: { login: "github-actions[bot]" }, closed_at: "2026-02-01T00:00:00Z", title: "regression", body: marker, html_url: "https://github.com/owner/repo/issues/11" },
    ]), { status: 200 })
  }
  const tool = await freshTool()
  const result = JSON.parse(await tool.execute({
    fingerprint: "audit-contract-drift-calendar-store-py",
    finding_id: "custom-booking-null-event-type",
    title: "Unexpected null",
    body,
  }))
  assert.equal(result.status, "regression")
  assert.match(created.body, /https:\/\/github\.com\/owner\/repo\/issues\/11/)
  assert.match(created.body, /https:\/\/github\.com\/owner\/repo\/pull\/9/)
})

test("simultaneous tool calls cannot create two issues in one run", async () => {
  process.env.GITHUB_REPOSITORY = "owner/repo"
  process.env.GH_TOKEN = "test-token"
  let release, notify
  const gate = new Promise((resolve) => { release = resolve })
  const started = new Promise((resolve) => { notify = resolve })
  let posts = 0
  globalThis.fetch = async (url, options = {}) => {
    if (options.method === "POST") {
      posts += 1
      return new Response(JSON.stringify({ number: 10, html_url: "https://github.com/owner/repo/issues/10" }), { status: 201 })
    }
    notify()
    await gate
    return new Response("[]", { status: 200 })
  }
  const tool = await freshTool()
  const args = {
    fingerprint: "audit-contract-drift-calendar-store-py",
    finding_id: "custom-booking-null-event-type",
    title: "Unexpected null",
    body,
  }
  const first = tool.execute(args)
  await started
  const second = tool.execute(args)
  // Release the first request before awaiting both calls so a failed assertion cannot hang the test.
  release()
  const outcomes = await Promise.allSettled([first, second])
  assert.equal(outcomes.filter((result) => result.status === "fulfilled").length, 1)
  assert.equal(posts, 1)
})

test("an uncertain create response cannot be retried in the same run", async () => {
  process.env.GITHUB_REPOSITORY = "owner/repo"
  process.env.GH_TOKEN = "test-token"
  let posts = 0
  globalThis.fetch = async (url, options = {}) => {
    if (options.method === "POST") {
      posts += 1
      throw new Error("connection lost after request")
    }
    return new Response("[]", { status: 200 })
  }
  const tool = await freshTool()
  const args = {
    fingerprint: "audit-contract-drift-calendar-store-py",
    finding_id: "custom-booking-null-event-type",
    title: "Unexpected null",
    body,
  }
  await assert.rejects(() => tool.execute(args))
  await assert.rejects(() => tool.execute(args))
  assert.equal(posts, 1)
})

test("another problem in the same file cannot reuse this run's created issue", async () => {
  process.env.GITHUB_REPOSITORY = "owner/repo"
  process.env.GH_TOKEN = "test-token"
  globalThis.fetch = async (url, options = {}) => options.method === "POST"
    ? new Response(JSON.stringify({ number: 10, html_url: "https://github.com/owner/repo/issues/10" }), { status: 201 })
    : new Response("[]", { status: 200 })
  const tool = await freshTool()
  const args = {
    fingerprint: "audit-contract-drift-calendar-store-py",
    finding_id: "custom-booking-null-event-type",
    title: "Unexpected null",
    body,
  }
  await tool.execute(args)
  await assert.rejects(() => tool.execute({ ...args, finding_id: "different-problem" }), /at most one/)
})
