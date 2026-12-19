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
const NORMAL_FINGERPRINT = new RegExp(`^audit-(${RULE_IDS.join("|")})-(.+)$`)
const REPO_PATTERN = /^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/
const MAX_PATH_SLUG_LENGTH = 40
const MAX_FINGERPRINT_LENGTH = 80
const MAX_TITLE_LENGTH = 120
const MAX_BODY_LENGTH = 60000
const MAX_PAGES = 20

let createdInRun = null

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

function validateBody(body, fingerprint) {
  const text = normalizeText(body, "body", MAX_BODY_LENGTH)
  if (fingerprint === TRAINING_FINGERPRINT) {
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

async function findExisting(repo, fingerprint) {
  const titleToken = `[${fingerprint}]`
  const bodyMarker = `<!-- audit-fingerprint: ${fingerprint} -->`
  for (let page = 1; page <= MAX_PAGES; page += 1) {
    const issues = await github(`/repos/${repo}/issues?state=all&per_page=100&page=${page}`)
    if (!Array.isArray(issues)) fail("unexpected GitHub issue list response")
    for (const issue of issues) {
      if (!issue || issue.pull_request) continue
      const title = typeof issue.title === "string" ? issue.title : ""
      const body = typeof issue.body === "string" ? issue.body : ""
      if (title.includes(titleToken) || body.includes(bodyMarker)) {
        return { number: issue.number, url: issue.html_url, title }
      }
    }
    if (issues.length < 100) return null
  }
  fail("too many issues to deduplicate safely; refusing to create an issue")
}

export default {
  description:
    "Deduplicate and create the single GitHub issue for this audit run. " +
    "The tool finds an existing issue by fingerprint and returns it without creating a duplicate; " +
    "otherwise it creates at most one issue with the needs-triage label. " +
    "It adds the required audit disclaimers and fingerprint marker to the body.",
  args: {
    fingerprint: {
      type: "string",
      description:
        "Stable fingerprint audit-<rule-id>-<path-slug>, or audit-training-manual in training mode. " +
        "The path slug is normalized to lower-case a-z0-9 words joined by single hyphens (max 40 chars).",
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
    if (!args || typeof args !== "object") fail("arguments must be an object")
    const repo = process.env.GITHUB_REPOSITORY || ""
    if (!REPO_PATTERN.test(repo)) fail("GITHUB_REPOSITORY is not configured")
    const fingerprint = validateFingerprint(args.fingerprint)
    const title = normalizeText(args.title, "title", MAX_TITLE_LENGTH).replace(/\s+/g, " ")
    if (/[\r\n]/.test(args.title)) fail("title must be a single line")
    const body = validateBody(args.body, fingerprint)

    if (createdInRun) {
      if (createdInRun.fingerprint === fingerprint) {
        return JSON.stringify({ status: "created", fingerprint, issue: createdInRun.issue, url: createdInRun.url })
      }
      fail(`at most one audit issue may be created per run; already created #${createdInRun.issue}`)
    }

    const existing = await findExisting(repo, fingerprint)
    if (existing) {
      return JSON.stringify({ status: "existing", fingerprint, issue: existing.number, url: existing.url })
    }

    const training = fingerprint === TRAINING_FINGERPRINT
    const header = [
      "> *This was generated by AI during scheduled audit.*",
      ...(training ? ["**TRAINING ONLY — учебная задача, не production-дефект.**"] : []),
      `<!-- audit-fingerprint: ${fingerprint} -->`,
      ...(process.env.GITHUB_SERVER_URL && process.env.GITHUB_RUN_ID
        ? [`Audit run: ${process.env.GITHUB_SERVER_URL}/${repo}/actions/runs/${process.env.GITHUB_RUN_ID}`]
        : []),
    ].join("\n")
    const fullTitle = training
      ? `[audit][training][${fingerprint}] ${title}`
      : `[audit][${fingerprint}] ${title}`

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
    createdInRun = { fingerprint, issue: created.number, url: created.html_url }
    return JSON.stringify({ status: "created", fingerprint, issue: created.number, url: created.html_url })
  },
}
