// Bounded GitHub issue tool for the scheduled audit workflow.
//
// The audit job denies bash/edit/webfetch/websearch/task and grants only this
// tool plus read-only repository inspection. The tool is denied globally in
// opencode.json and allowed only by the audit job's OPENCODE_PERMISSION.
// Deduplication and the one-issue limit are enforced here, in code, so
// prompt-injected content cannot call gh api or create duplicates by changing
// shell commands.

const RULE_IDS = [
  "contract-drift",
  "generated-drift",
  "workflow-permissions",
  "docs-drift",
  "test-gap",
  "domain-rule",
  "secrets",
]
const TRAINING_FINGERPRINT = "audit-training-manual"
const SANDBOX_TRAINING_FINGERPRINT = "audit-test-gap-sandbox-regression-fixture"
const SANDBOX_REPOSITORY = "Spring-Silver-Bird/calendar-audit-sandbox"
const NORMAL_FINGERPRINT = new RegExp(`^audit-(${RULE_IDS.join("|")})-(.+)$`)
const REPO_PATTERN = /^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/
const MAX_PATH_SLUG_LENGTH = 40
const MAX_FINGERPRINT_LENGTH = 80
const MAX_TITLE_LENGTH = 120
const MAX_BODY_LENGTH = 60000
const MAX_PAGES = 20
// Explicitly verified legacy issue-to-finding mappings; unknown legacy matches
// remain ambiguous and must not silently collapse different findings.
const LEGACY_FINDINGS = {
  "Spring-Silver-Bird/ai-for-developers-project-387": {
    45: "audit-v2-contract-drift-custom-booking-null-event-type",
    47: "audit-v2-contract-drift-invalid-event-type-with-custom-booking",
  },
}

let createdInRun = null
let inProgress = false
let createAttempted = false

function fail(message) {
  throw new Error(message)
}

function normalizeText(value, field, maxLength) {
  if (typeof value !== "string") fail(`${field} must be a string`)
  const text = value.trim()
  if (!text) fail(`${field} must not be empty`)
  if (text.length > maxLength) fail(`${field} is too long (max ${maxLength} characters)`)
  if (/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/.test(text)) {
    fail(`${field} contains control characters`)
  }
  return text
}

function slugifyPath(raw) {
  return raw
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, MAX_PATH_SLUG_LENGTH)
    .replace(/-+$/g, "")
}

function validateFingerprint(raw) {
  if (typeof raw !== "string") fail("fingerprint must be a string")
  const text = raw.trim()
  if (text === TRAINING_FINGERPRINT) {
    if (process.env.TRAINING !== "true") {
      fail("audit-training-manual is allowed only when TRAINING=true")
    }
    return text
  }
  const match = NORMAL_FINGERPRINT.exec(text)
  if (!match) {
    fail(
      "fingerprint must match audit-<rule>-<path> using one of: " +
        RULE_IDS.join(", ") +
        " (for example audit-docs-drift-readme-md)",
    )
  }
  const slug = slugifyPath(match[2])
  if (!slug) fail("fingerprint path slug must contain at least one letter or digit")
  const fingerprint = `audit-${match[1]}-${slug}`
  if (fingerprint.length > MAX_FINGERPRINT_LENGTH) {
    fail(`fingerprint is too long (max ${MAX_FINGERPRINT_LENGTH} characters)`)
  }
  return fingerprint
}

function validateBody(body, training) {
  const text = normalizeText(body, "body", MAX_BODY_LENGTH)
  if (training) {
    if (!/^##\s+Training task\b/m.test(text)) {
      fail("training issue body must include a '## Training task' section")
    }
    return text
  }
  if (!/^##\s+Finding\b/m.test(text)) fail("finding body must include a '## Finding' section")
  for (const field of ["SEVERITY:", "FILE:", "CONDITION:", "IMPACT:", "EVIDENCE:"]) {
    if (!text.includes(field)) fail(`finding body must include '${field}'`)
  }
  return text
}

async function github(path, init = {}) {
  const token = process.env.GH_TOKEN || process.env.GITHUB_TOKEN
  if (!token) fail("GitHub token is not configured")
  const base = (process.env.GITHUB_API_URL || "https://api.github.com").replace(/\/$/, "")
  const response = await fetch(`${base}${path}`, {
    ...init,
    headers: {
      Accept: "application/vnd.github+json",
      Authorization: `Bearer ${token}`,
      "X-GitHub-Api-Version": "2022-11-28",
      "User-Agent": "scheduled-repository-audit",
      ...(init.body ? { "Content-Type": "application/json" } : {}),
      ...(init.headers || {}),
    },
  })
  const text = await response.text()
  let data = null
  try {
    data = text ? JSON.parse(text) : null
  } catch {
    data = null
  }
  if (!response.ok) {
    const detail = data && typeof data.message === "string" ? data.message : text.slice(0, 300)
    fail(`GitHub API ${response.status} for ${path}: ${detail}`)
  }
  return data
}

async function findExisting(repo, fingerprint, findingKey) {
  const titleToken = `[${fingerprint}]`
  const bodyMarker = `<!-- audit-fingerprint: ${fingerprint} -->`
  const matches = []
  let complete = false
  for (let page = 1; page <= MAX_PAGES; page += 1) {
    const issues = await github(`/repos/${repo}/issues?state=all&per_page=100&page=${page}`)
    if (!Array.isArray(issues)) fail("unexpected GitHub issue list response")
    for (const issue of issues) {
      if (!issue || issue.pull_request) continue
      const title = typeof issue.title === "string" ? issue.title : ""
      const body = typeof issue.body === "string" ? issue.body : ""
      const isLegacyMatch = title.includes(titleToken) || body.includes(bodyMarker)
      const v2Marker = /<!-- audit-finding-v2: ([a-z0-9-]+) -->/.exec(body)
      const knownLegacyKey = LEGACY_FINDINGS[repo]?.[issue.number]
      const relevant = findingKey
        ? v2Marker?.[1] === findingKey || knownLegacyKey === findingKey || (isLegacyMatch && !v2Marker)
        : isLegacyMatch
      if (relevant && issue.user?.login !== "github-actions[bot]") {
        fail(`issue #${issue.number} is not an audit-bot issue; human review required`)
      }
      if (findingKey && knownLegacyKey === findingKey && !v2Marker) {
        matches.push({ number: issue.number, url: issue.html_url, title, state: issue.state, closedAt: issue.closed_at })
        continue
      }
      if (findingKey && isLegacyMatch && !v2Marker) {
        fail(`legacy issue #${issue.number} requires human review before matching a specific finding`)
      }
      if ((findingKey && v2Marker?.[1] === findingKey) || (!findingKey && isLegacyMatch)) {
        matches.push({ number: issue.number, url: issue.html_url, title, state: issue.state, closedAt: issue.closed_at })
      }
    }
    if (issues.length < 100) {
      complete = true
      break
    }
  }
  if (!complete) fail("too many issues to deduplicate safely; refusing to create an issue")
  if (!findingKey) return matches[0] ?? null
  if (matches.some((issue) => issue.state !== "open" && issue.state !== "closed")) fail("unknown issue state")
  const open = matches.filter((issue) => issue.state === "open")
  if (open.length > 1) fail("multiple open issues match this finding; human review required")
  if (open.length === 1) return open[0]
  if (matches.length <= 1) return matches[0] ?? null
  if (matches.some((issue) => !issue.closedAt || !Number.isFinite(Date.parse(issue.closedAt)))) {
    fail("cannot order closed issues safely")
  }
  matches.sort((a, b) => Date.parse(b.closedAt) - Date.parse(a.closedAt))
  if (Date.parse(matches[0].closedAt) === Date.parse(matches[1].closedAt)) fail("ambiguous closed issue history")
  return matches[0]
}

async function closedByPullRequest(repo, issueNumber) {
  const [owner, name] = repo.split("/")
  const query = `query($owner: String!, $name: String!, $number: Int!) {
    repository(owner: $owner, name: $name) {
      issue(number: $number) {
        state
        timelineItems(last: 1, itemTypes: [CLOSED_EVENT, REOPENED_EVENT]) {
          nodes { __typename ... on ClosedEvent { closer { __typename ... on PullRequest {
            number url merged mergedAt mergeCommit { oid } repository { nameWithOwner }
          } } } }
        }
      }
    }
  }`
  const response = await github("/graphql", {
    method: "POST",
    body: JSON.stringify({ query, variables: { owner, name, number: issueNumber } }),
  })
  if (response?.errors?.length || !response?.data?.repository?.issue) {
    fail("cannot verify closed issue history")
  }
  const issue = response.data.repository.issue
  if (issue.state !== "CLOSED" || !Array.isArray(issue.timelineItems?.nodes)) {
    fail("issue state or closure history changed while auditing")
  }
  const event = issue.timelineItems.nodes[0]
  const closer = event?.__typename === "ClosedEvent" ? event.closer : null
  if (
    closer?.__typename !== "PullRequest" ||
    closer.merged !== true ||
    closer.repository?.nameWithOwner !== repo ||
    !Number.isInteger(closer.number) || closer.number < 1 ||
    typeof closer.url !== "string" ||
    !/^[0-9a-f]{40}$/i.test(closer.mergeCommit?.oid ?? "")
  ) return null
  return closer
}

async function fixIsInAuditedCommit(repo, mergeCommit) {
  const head = process.env.GITHUB_SHA ?? ""
  if (!/^[0-9a-f]{40}$/i.test(head)) return false
  const comparison = await github(`/repos/${repo}/compare/${mergeCommit}...${head}`)
  if (!["ahead", "identical", "behind", "diverged"].includes(comparison?.status)) {
    fail("cannot verify whether the fixing PR is in the audited commit")
  }
  return comparison.status === "ahead" || comparison.status === "identical"
}

export default {
  description:
    "Deduplicate and create the single GitHub issue for this audit run. " +
    "The tool matches problem identities, verifies closed issue history and creates a regression issue only after a confirmed fix. " +
    "Unclear history requires human review. It creates at most one issue per run with the needs-triage label.",
  args: {
    fingerprint: {
      type: "string",
      description:
        "Stable fingerprint audit-<rule-id>-<path-slug>, or audit-training-manual in training mode. " +
        "The path slug is normalized to lower-case a-z0-9 words joined by single hyphens (max 40 chars).",
    },
    finding_id: {
      type: "string",
      description: "Stable problem-specific identifier, independent of file path; use training-manual for training.",
    },
    title: {
      type: "string",
      description:
        "Short single-line finding title without the [audit]... prefix; in training mode start with 'Учебная задача:'.",
    },
    body: {
      type: "string",
      description:
        "Markdown body starting with '## Finding' (SEVERITY/FILE/CONDITION/IMPACT/EVIDENCE) for findings, " +
        "or '## Training task' in training mode. Do not include the generated disclaimer or fingerprint marker.",
    },
  },
  async execute(args) {
    if (inProgress) fail("another audit issue operation is already in progress")
    inProgress = true
    try {
      return await executeIssue(args)
    } finally {
      inProgress = false
    }
  },
}

async function executeIssue(args) {
    if (!args || typeof args !== "object") fail("arguments must be an object")
    const repo = process.env.GITHUB_REPOSITORY || ""
    if (!REPO_PATTERN.test(repo)) fail("GITHUB_REPOSITORY is not configured")
    const fingerprint = validateFingerprint(args.fingerprint)
    const sandboxTraining = fingerprint === SANDBOX_TRAINING_FINGERPRINT
    if (repo === SANDBOX_REPOSITORY && process.env.TRAINING === "true" && !sandboxTraining) {
      fail("sandbox training permits only the reserved educational fingerprint")
    }
    if (sandboxTraining && (repo !== SANDBOX_REPOSITORY || process.env.TRAINING !== "true" || process.env.GITHUB_EVENT_NAME !== "workflow_dispatch")) {
      fail("sandbox regression training is permitted only by manual dispatch in the sandbox")
    }
    if (sandboxTraining && args.finding_id !== "sandbox-regression-demo") {
      fail("sandbox regression training requires the reserved finding_id")
    }
    const training = fingerprint === TRAINING_FINGERPRINT || sandboxTraining
    const rule = NORMAL_FINGERPRINT.exec(fingerprint)?.[1]
    const findingId = fingerprint === TRAINING_FINGERPRINT ? null : args.finding_id
    if (fingerprint !== TRAINING_FINGERPRINT && (typeof findingId !== "string" || findingId.length > 80 || !/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(findingId))) {
      fail("finding_id must be a lower-case, hyphen-separated problem identifier")
    }
    const findingKey = findingId === null ? null : `audit-v2-${rule}-${findingId}`
    const title = normalizeText(args.title, "title", MAX_TITLE_LENGTH).replace(/\s+/g, " ")
    if (/[\r\n]/.test(args.title)) fail("title must be a single line")
    const body = validateBody(args.body, training)

    if (createdInRun) {
      if (createdInRun.fingerprint === fingerprint && createdInRun.findingKey === findingKey) {
        return JSON.stringify({ status: createdInRun.status, fingerprint, issue: createdInRun.issue, url: createdInRun.url })
      }
      fail(`at most one audit issue may be created per run; already created #${createdInRun.issue}`)
    }
    if (createAttempted) fail("a previous issue creation has an unknown outcome; human review required")

    const existing = await findExisting(repo, fingerprint, findingKey)
    let fixingPr = null
    if (existing) {
      if (existing.state === "closed" && findingKey) {
        fixingPr = await closedByPullRequest(repo, existing.number)
        if (!fixingPr || !(await fixIsInAuditedCommit(repo, fixingPr.mergeCommit.oid))) {
          return JSON.stringify({ status: "needs_review", fingerprint, issue: existing.number, url: existing.url })
        }
      } else {
        return JSON.stringify({ status: "existing", fingerprint, issue: existing.number, url: existing.url })
      }
    }

    if (fixingPr && (!/^https:\/\//.test(process.env.GITHUB_SERVER_URL ?? "") || !/^[0-9]+$/.test(process.env.GITHUB_RUN_ID ?? ""))) {
      fail("cannot publish a regression without a valid workflow run URL")
    }
    const header = [
      "> *This was generated by AI during scheduled audit.*",
      ...(training ? ["**TRAINING ONLY — учебная задача, не production-дефект.**"] : []),
      `<!-- audit-fingerprint: ${fingerprint} -->`,
      ...(findingKey ? [`<!-- audit-finding-v2: ${findingKey} -->`] : []),
      ...(fixingPr ? [
        `<!-- audit-regression: ${findingKey}:${existing.number}:${fixingPr.number} -->`,
        `Previous issue: ${existing.url}`,
        `Fixing PR: ${fixingPr.url}`,
      ] : []),
      ...(process.env.GITHUB_SERVER_URL && process.env.GITHUB_RUN_ID
        ? [`Audit run: ${process.env.GITHUB_SERVER_URL}/${repo}/actions/runs/${process.env.GITHUB_RUN_ID}`]
        : []),
      ...(/^[0-9a-f]{40}$/i.test(process.env.GITHUB_SHA ?? "")
        ? [`Audited commit: ${process.env.GITHUB_SHA}`]
        : []),
    ].join("\n")
    const fullTitle = training
      ? `[audit][training]${fixingPr ? "[regression]" : ""}[${fingerprint}] ${title}`
      : fixingPr ? `[audit][regression][${fingerprint}] ${title}` : `[audit][${fingerprint}] ${title}`

    createAttempted = true
    const created = await github(`/repos/${repo}/issues`, {
      method: "POST",
      body: JSON.stringify({
        title: fullTitle,
        body: `${header}\n\n${body}\n`,
        labels: ["needs-triage"],
      }),
    })
    if (!created || typeof created.number !== "number" || typeof created.html_url !== "string") {
      fail("unexpected GitHub issue create response")
    }
    const status = fixingPr ? "regression" : "created"
    createdInRun = { fingerprint, findingKey, status, issue: created.number, url: created.html_url }
    return JSON.stringify({ status, fingerprint, issue: created.number, url: created.html_url })
}
