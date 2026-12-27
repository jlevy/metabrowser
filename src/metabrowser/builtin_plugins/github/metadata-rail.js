// Responsive 15 rem right-hand GitHub companion rail (wide panes >= 70rem, matching
// Markdown and Overview rails), collapsing cleanly to a borderless top disclosure strip
// on narrow panes, shared by Pull Request and Issue pages (`docs/design-system.md`,
// "Companion Rails").
//
// Only populated sections are rendered (zero empty-placeholder noise on read-only pages),
// and Labels live canonically in `.github-pull-header` across every tab rather than being
// duplicated in the rail. Populated sections follow GitHub's canonical order:
//
// - Pull Requests: Reviewers -> Assignees -> Projects -> Milestone -> Development ->
//   Participants -> Lock
// - Issues: Assignees -> Type -> Projects -> Milestone -> Relationships -> Development ->
//   Participants (omitted when 0 human participants) -> Lock
//
// Loaded on demand inside `builtin_plugins/github/` (zero eager startup bytes).

import {
  authorLabel,
  avatarUrl,
  entityMention,
  h,
  issueMentionState,
  stateBadge,
} from "./github-ui.js";

let railInstanceCounter = 0;

/**
 * Compute a safe internal or external href for a rail linked entity.
 *
 * @param {"issue" | "pull"} kind
 * @param {RailLinkedEntity} entity
 * @returns {{href: string | null, external: boolean}}
 */
function railEntityLink(kind, entity) {
  const external = Boolean(entity.repository);
  if (external) {
    return { href: entity.href ?? null, external: true };
  }
  const num =
    typeof entity.number === "number" && Number.isSafeInteger(entity.number) && entity.number >= 1
      ? entity.number
      : 0;
  return {
    href: num > 0 ? (kind === "pull" ? `/pull/${num}` : `/issue/${num}`) : null,
    external: false,
  };
}

/**
 * @typedef {"pull" | "issue"} MetadataRailKind
 * @typedef {{login: string, avatar_url?: string | null, is_bot?: boolean}} RailActor
 * @typedef {{slug: string, name?: string | null}} RailTeam
 * @typedef {{login: string, avatar_url?: string | null, state?: string | null}} RailReviewer
 * @typedef {{number?: number | null, title: string, state?: string | null, open_issues?: number | null, closed_issues?: number | null}} RailMilestone
 * @typedef {{name: string, color?: string | null, description?: string | null}} RailIssueType
 * @typedef {{title: string, status?: string | null}} RailProject
 * @typedef {{number: number, title: string, state: string, state_reason?: string | null, repository?: string | null, href?: string | null}} RailLinkedEntity
 * @typedef {{total: number, completed: number, percent_completed?: number}} SubIssuesSummary
 *
 * What a rail is drawn from. `development` is null while nobody has read what is linked,
 * which the rail says apart from none.
 *
 * @typedef {{
 *   kind: MetadataRailKind,
 *   reviewers?: RailReviewer[],
 *   requestedTeams?: RailTeam[],
 *   assignees?: RailActor[],
 *   issueType?: RailIssueType | null,
 *   projects?: RailProject[],
 *   milestone?: RailMilestone | null,
 *   parentIssue?: RailLinkedEntity | null,
 *   subIssues?: RailLinkedEntity[],
 *   subIssuesSummary?: SubIssuesSummary | null,
 *   development?: RailLinkedEntity[] | null,
 *   participants?: RailActor[],
 *   locked?: boolean,
 *   activeLockReason?: string | null,
 * }} MetadataRailInput
 *
 * @typedef {{
 *   id: "reviewers" | "assignees" | "type" | "projects" | "milestone" | "relationships" | "development" | "participants" | "lock",
 *   heading: string,
 *   count: number,
 *   note?: string,
 * }} MetadataRailSectionSummary
 *
 * @typedef {{
 *   kind: MetadataRailKind,
 *   sections: MetadataRailSectionSummary[],
 *   summaryBits: string[],
 *   summaryText: string,
 * }} MetadataRailDescription
 */

/**
 * Pure description of which populated metadata rail sections appear, in GitHub's order,
 * and their counts. Empty sections are omitted (read-only pages do not show edit prompts),
 * except one whose content nobody has read, which says so in its `note`,
 * and Labels live canonically in `.github-pull-header`. Used by browserless tests and by
 * `renderMetadataRail`.
 *
 * @param {MetadataRailInput} input
 * @returns {MetadataRailDescription}
 */
export function describeMetadataRail(input) {
  const reviewers = Array.isArray(input.reviewers) ? input.reviewers : [];
  const requestedTeams = Array.isArray(input.requestedTeams) ? input.requestedTeams : [];
  const assignees = Array.isArray(input.assignees) ? input.assignees : [];
  const projects = Array.isArray(input.projects) ? input.projects : [];
  const milestone = input.milestone ?? null;
  const issueType = input.issueType ?? null;
  const parentIssue = input.parentIssue ?? null;
  const subIssues = Array.isArray(input.subIssues) ? input.subIssues : [];
  const subTotal = input.subIssuesSummary?.total ?? subIssues.length;
  const development = Array.isArray(input.development) ? input.development : [];
  const rawParticipants = Array.isArray(input.participants) ? input.participants : [];
  const humanParticipants = rawParticipants.filter((p) => p.is_bot !== true);
  const locked = input.locked === true;

  /** @type {MetadataRailSectionSummary[]} */
  const sections = [];

  const reviewerCount = reviewers.length + requestedTeams.length;
  if (input.kind === "pull" && reviewerCount > 0) {
    sections.push({
      id: "reviewers",
      heading: "Reviewers",
      count: reviewerCount,
    });
  }

  if (assignees.length > 0) {
    sections.push({
      id: "assignees",
      heading: "Assignees",
      count: assignees.length,
    });
  }

  if (input.kind === "issue" && issueType !== null) {
    sections.push({
      id: "type",
      heading: "Type",
      count: 1,
    });
  }

  if (projects.length > 0) {
    sections.push({
      id: "projects",
      heading: "Projects",
      count: projects.length,
    });
  }

  if (milestone !== null) {
    sections.push({
      id: "milestone",
      heading: "Milestone",
      count: 1,
    });
  }

  if (input.kind === "issue" && (parentIssue !== null || subTotal > 0)) {
    sections.push({
      id: "relationships",
      heading: "Relationships",
      count: (parentIssue !== null ? 1 : 0) + subTotal,
    });
  }

  // Links nobody has read are said to be so: an omitted section would say there are none.
  if (development.length > 0 || input.development === null) {
    sections.push({
      id: "development",
      heading: "Development",
      count: development.length,
      ...(input.development === null ? { note: "Not fetched yet" } : {}),
    });
  }

  // On Issues, omit Participants when there are 0 human participants (matches GitHub).
  const shownParticipantCount =
    input.kind === "issue" ? humanParticipants.length : rawParticipants.length;
  if (shownParticipantCount > 0) {
    sections.push({
      id: "participants",
      heading: "Participants",
      count: shownParticipantCount,
    });
  }

  if (locked) {
    sections.push({
      id: "lock",
      heading: "Conversation locked",
      count: 1,
    });
  }

  /** @type {string[]} */
  const summaryBits = [];
  if (input.kind === "pull" && reviewerCount > 0) {
    summaryBits.push(`${reviewerCount} ${reviewerCount === 1 ? "reviewer" : "reviewers"}`);
  }
  if (assignees.length > 0) {
    summaryBits.push(`${assignees.length} ${assignees.length === 1 ? "assignee" : "assignees"}`);
  }
  if (input.kind === "issue" && issueType) {
    summaryBits.push(issueType.name);
  }
  if (projects.length > 0) {
    summaryBits.push(`${projects.length} ${projects.length === 1 ? "project" : "projects"}`);
  }
  if (milestone) {
    summaryBits.push(milestone.title);
  }
  const relationshipCount = input.kind === "issue" ? (parentIssue !== null ? 1 : 0) + subTotal : 0;
  if (relationshipCount > 0) {
    summaryBits.push(
      `${relationshipCount} ${relationshipCount === 1 ? "relationship" : "relationships"}`,
    );
  }
  if (development.length > 0) {
    summaryBits.push(`${development.length} linked`);
  }
  if (locked) {
    summaryBits.push("Locked");
  }
  if (summaryBits.length === 0 && shownParticipantCount > 0) {
    summaryBits.push(
      `${shownParticipantCount} ${shownParticipantCount === 1 ? "participant" : "participants"}`,
    );
  }
  const summaryText = summaryBits.length > 0 ? `Details · ${summaryBits.join(" · ")}` : "Details";

  return { kind: input.kind, sections, summaryBits, summaryText };
}

/**
 * Render the responsive right-hand companion rail DOM (and narrow-pane borderless top
 * disclosure) for a Pull Request or Issue. Returns `null` when no populated sections
 * exist so the page keeps a clean single reading column without an empty rail.
 *
 * @param {MetadataRailInput} input
 * @param {{mb: MetabrowserPublicSdk, onOpenRoute?: (href: string) => void}} deps
 * @returns {HTMLElement | null}
 */
export function renderMetadataRail(input, deps) {
  const { mb, onOpenRoute } = deps;
  const described = describeMetadataRail(input);
  if (described.sections.length === 0) {
    return null;
  }
  const reviewers = Array.isArray(input.reviewers) ? input.reviewers : [];
  const requestedTeams = Array.isArray(input.requestedTeams) ? input.requestedTeams : [];
  const assignees = Array.isArray(input.assignees) ? input.assignees : [];
  const projects = Array.isArray(input.projects) ? input.projects : [];
  const milestone = input.milestone ?? null;
  const issueType = input.issueType ?? null;
  const parentIssue = input.parentIssue ?? null;
  const subIssues = Array.isArray(input.subIssues) ? input.subIssues : [];
  const subSummary = input.subIssuesSummary ?? null;
  const development = Array.isArray(input.development) ? input.development : [];
  const rawParticipants = Array.isArray(input.participants) ? input.participants : [];
  const shownParticipants =
    input.kind === "issue" ? rawParticipants.filter((p) => p.is_bot !== true) : rawParticipants;

  /** @type {HTMLElement[]} */
  const sectionNodes = [];

  for (const spec of described.sections) {
    /** @type {HTMLElement[]} */
    const bodyChildren = [];
    switch (spec.id) {
      case "reviewers": {
        const list = h("ul", { class: "github-rail-list" });
        for (const rev of reviewers) {
          const stateKey = (rev.state ?? "PENDING").toUpperCase();
          const badgeLabel =
            stateKey === "APPROVED"
              ? "approved"
              : stateKey === "CHANGES_REQUESTED"
                ? "changes requested"
                : stateKey === "COMMENTED"
                  ? "commented"
                  : "pending";
          list.append(
            h("li", { class: "github-rail-row" }, [
              authorLabel(mb, rev.login, rev.avatar_url ?? null),
              stateBadge(stateKey, badgeLabel, "review"),
            ]),
          );
        }
        for (const team of requestedTeams) {
          list.append(
            h("li", { class: "github-rail-row" }, [
              h("span", { class: "github-team-mention" }, [team.name || team.slug]),
              stateBadge("PENDING", "pending", "review"),
            ]),
          );
        }
        bodyChildren.push(list);
        break;
      }
      case "assignees": {
        const list = h("ul", { class: "github-rail-list" });
        for (const actor of assignees) {
          list.append(
            h("li", { class: "github-rail-row" }, [
              authorLabel(mb, actor.login, actor.avatar_url ?? null),
            ]),
          );
        }
        bodyChildren.push(list);
        break;
      }
      case "type": {
        if (issueType) {
          bodyChildren.push(
            h(
              "span",
              {
                class: "github-issue-type-pill",
                ...(issueType.description ? { "data-tip-text": issueType.description } : {}),
              },
              [issueType.name],
            ),
          );
        }
        break;
      }
      case "projects": {
        const list = h("ul", { class: "github-rail-list" });
        for (const proj of projects) {
          list.append(
            h("li", { class: "github-rail-row" }, [
              h("span", { class: "github-rail-item-title" }, [proj.title]),
              proj.status
                ? h("span", { class: "file-header-badge github-role-badge" }, [proj.status])
                : null,
            ]),
          );
        }
        bodyChildren.push(list);
        break;
      }
      case "milestone": {
        if (milestone !== null) {
          const openN =
            typeof milestone.open_issues === "number" &&
            Number.isFinite(milestone.open_issues) &&
            milestone.open_issues >= 0
              ? milestone.open_issues
              : null;
          const closedN =
            typeof milestone.closed_issues === "number" &&
            Number.isFinite(milestone.closed_issues) &&
            milestone.closed_issues >= 0
              ? milestone.closed_issues
              : null;
          const totalN = openN !== null && closedN !== null ? openN + closedN : 0;
          const pct =
            totalN > 0 && closedN !== null
              ? Math.max(0, Math.min(100, Math.round((closedN / totalN) * 100)))
              : null;
          const block = h("div", { class: "github-rail-milestone" }, [
            h("span", { class: "github-milestone-pill" }, [milestone.title]),
          ]);
          if (pct !== null) {
            block.append(
              h("div", { class: "github-rail-progress", "aria-label": `${pct}% complete` }, [
                h("div", { class: "github-rail-progress-fill", style: `width:${pct}%` }),
              ]),
            );
          }
          bodyChildren.push(block);
        }
        break;
      }
      case "relationships": {
        const wrap = h("div", { class: "github-rail-relationships" });
        if (parentIssue) {
          const link = railEntityLink("issue", parentIssue);
          wrap.append(
            h("div", { class: "github-rail-sublabel" }, ["Parent"]),
            entityMention({
              kind: "issue",
              state: issueMentionState(parentIssue.state, parentIssue.state_reason),
              state_reason: parentIssue.state_reason ?? null,
              title: parentIssue.title,
              number: parentIssue.number,
              href: link.href,
              external: link.external,
              repository: parentIssue.repository ?? null,
              onOpen: onOpenRoute,
              mb,
            }),
          );
        }
        if (subSummary && subSummary.total > 0) {
          const done = mb.formatInteger(subSummary.completed);
          const total = mb.formatInteger(subSummary.total);
          wrap.append(
            h("div", { class: "github-rail-sublabel" }, [
              "Sub-issues ",
              h("span", { class: "heading-tally-dot", "aria-hidden": "true" }, ["·"]),
              " ",
              h("span", { class: "summary-number" }, [done]),
              " of ",
              h("span", { class: "summary-number" }, [total]),
              " completed",
            ]),
          );
        }
        if (subIssues.length > 0) {
          const list = h("ul", { class: "github-rail-list" });
          for (const sub of subIssues) {
            const link = railEntityLink("issue", sub);
            list.append(
              h("li", { class: "github-rail-row" }, [
                entityMention({
                  kind: "issue",
                  state: issueMentionState(sub.state, sub.state_reason),
                  state_reason: sub.state_reason ?? null,
                  title: sub.title,
                  number: sub.number,
                  href: link.href,
                  external: link.external,
                  repository: sub.repository ?? null,
                  onOpen: onOpenRoute,
                  mb,
                }),
              ]),
            );
          }
          wrap.append(list);
        }
        bodyChildren.push(wrap);
        break;
      }
      case "development": {
        if (spec.note !== undefined) {
          bodyChildren.push(h("p", { class: "github-rail-note" }, [spec.note]));
          break;
        }
        const list = h("ul", { class: "github-rail-list" });
        const targetKind = input.kind === "pull" ? "issue" : "pull";
        for (const item of development) {
          const link = railEntityLink(targetKind, item);
          const state =
            targetKind === "issue" ? issueMentionState(item.state, item.state_reason) : item.state;
          list.append(
            h("li", { class: "github-rail-row" }, [
              entityMention({
                kind: targetKind,
                state,
                state_reason: targetKind === "issue" ? (item.state_reason ?? null) : null,
                title: item.title,
                number: item.number,
                href: link.href,
                external: link.external,
                repository: item.repository ?? null,
                onOpen: onOpenRoute,
                mb,
              }),
            ]),
          );
        }
        bodyChildren.push(list);
        break;
      }
      case "participants": {
        const headingCount = mb.formatInteger(shownParticipants.length);
        const grid = h("div", {
          class: "github-rail-participants",
          "aria-label": `${headingCount} ${shownParticipants.length === 1 ? "participant" : "participants"}`,
        });
        for (const actor of shownParticipants) {
          grid.append(
            h("span", { class: "github-rail-participant-chip", "data-tip-text": actor.login }, [
              authorLabel(mb, actor.login, avatarUrl(actor.avatar_url)),
            ]),
          );
        }
        bodyChildren.push(grid);
        break;
      }
      case "lock": {
        const detail = input.activeLockReason
          ? `Locked as ${input.activeLockReason}; conversation is limited to collaborators.`
          : "This conversation is locked and limited to collaborators.";
        bodyChildren.push(h("p", { class: "github-rail-note" }, [detail]));
        break;
      }
    }

    const headingEl = h("h3", { class: "companion-rail-heading" }, [
      spec.heading,
      ...(spec.id === "participants"
        ? [
            h("span", { class: "heading-tally" }, [
              " ",
              h("span", { class: "heading-tally-dot", "aria-hidden": "true" }, ["·"]),
              " ",
              h("span", { class: "heading-tally-figure" }, [
                mb.formatInteger(shownParticipants.length),
              ]),
            ]),
          ]
        : []),
    ]);
    sectionNodes.push(
      h("section", { class: "github-rail-section", "data-rail-section": spec.id }, [
        headingEl,
        ...bodyChildren,
      ]),
    );
  }

  const sectionsId = `github-rail-sections-${++railInstanceCounter}`;
  const railContent = h("div", { class: "github-rail-sections", id: sectionsId }, sectionNodes);
  // Wide panes (>= 70rem) show the rail persistently beside the conversation; narrow panes
  // collapse it to a flat, borderless top disclosure strip aligned to `--content-padding-x`,
  // reusing `.companion-rail-heading` + `.heading-tally`.
  /** @type {(HTMLElement | string)[]} */
  const summaryParts = [h("span", { class: "companion-rail-heading" }, ["Details"])];
  if (described.summaryBits.length > 0) {
    summaryParts.push(
      h("span", { class: "heading-tally github-rail-narrow-summary-bits" }, [
        h("span", { class: "heading-tally-dot", "aria-hidden": "true" }, ["·"]),
        ` ${described.summaryBits.join(" · ")}`,
      ]),
    );
  }
  const narrowSummary = h(
    "summary",
    { class: "section-disclosure-trigger disclosure-toggle github-rail-narrow-summary" },
    summaryParts,
  );
  narrowSummary.setAttribute("aria-controls", sectionsId);
  narrowSummary.setAttribute("aria-expanded", "false");
  const narrowDisclosure = h("details", { class: "github-rail-narrow-disclosure" }, [
    narrowSummary,
  ]);
  narrowDisclosure.addEventListener("toggle", () => {
    narrowSummary.setAttribute("aria-expanded", String(narrowDisclosure.hasAttribute("open")));
  });
  const wideAside = h(
    "aside",
    {
      class: "github-metadata-rail",
      "aria-label": `${input.kind === "pull" ? "Pull request" : "Issue"} details`,
    },
    [narrowDisclosure, railContent],
  );
  return wideAside;
}
