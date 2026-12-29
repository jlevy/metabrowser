export const PLACEMENT_ORDER = Object.freeze({ summary: 0, content: 1, supplemental: 2 });
const PRESENTATIONS = new Set(["surface", "document"]);
/** @typedef {{message: string, retryable: boolean}} PanelErrorClassification */
/** @typedef {{label: string, href: string, className?: string, viewId?: string, fragment?: string}} PanelHeadingAction */
/** @typedef {{label: string, placement: "summary" | "content" | "supplemental", presentation: "surface" | "document", resolve: (...args: Array<any>) => any, mount: (...args: Array<any>) => any, order?: number, required?: boolean, printable?: boolean, collapsible?: boolean, defaultExpanded?: boolean, persistCollapsed?: boolean, sectionName?: string, headingAction?: PanelHeadingAction, classifyError?: (error: unknown) => PanelErrorClassification}} PanelSpec */
/** @typedef {Readonly<PanelSpec & {id: string}>} PanelDescriptor */

/** @param {string} id */
export function validatePanelId(id) {
  if (!/^[a-z][a-z0-9-]*\.[a-z][a-z0-9-]*$/.test(id)) {
    throw new TypeError("panel id must be plugin-qualified, for example example.license");
  }
}

/** @param {unknown} raw @returns {boolean} */
function isSafeRelativeHref(raw) {
  return (
    typeof raw === "string" &&
    raw.length > 0 &&
    raw === raw.trim() &&
    !/\p{Cc}/u.test(raw) &&
    raw.startsWith("/") &&
    !raw.startsWith("//") &&
    !raw.startsWith("/\\")
  );
}

/** @param {PanelSpec} spec */
export function validatePanelSpec(spec) {
  if (!spec || typeof spec !== "object") {
    throw new TypeError("panel spec must be an object");
  }
  if (typeof spec.label !== "string" || !spec.label.trim()) {
    throw new TypeError("panel label must be a non-empty string");
  }
  if (!(spec.placement in PLACEMENT_ORDER)) {
    throw new TypeError("panel placement must be summary, content, or supplemental");
  }
  if (!PRESENTATIONS.has(spec.presentation)) {
    throw new TypeError("panel presentation must be surface or document");
  }
  if (typeof spec.resolve !== "function" || typeof spec.mount !== "function") {
    throw new TypeError("panel spec requires resolve and mount functions");
  }
  if (
    spec.order !== undefined &&
    (typeof spec.order !== "number" || !Number.isFinite(spec.order))
  ) {
    throw new TypeError("panel order must be a finite number");
  }
  if (spec.required !== undefined && typeof spec.required !== "boolean") {
    throw new TypeError("panel required must be boolean");
  }
  if (spec.printable !== undefined && typeof spec.printable !== "boolean") {
    throw new TypeError("panel printable must be boolean");
  }
  if (spec.collapsible !== undefined && typeof spec.collapsible !== "boolean") {
    throw new TypeError("panel collapsible must be boolean");
  }
  if (spec.defaultExpanded !== undefined && typeof spec.defaultExpanded !== "boolean") {
    throw new TypeError("panel defaultExpanded must be boolean");
  }
  if (spec.persistCollapsed !== undefined && typeof spec.persistCollapsed !== "boolean") {
    throw new TypeError("panel persistCollapsed must be boolean");
  }
  if (
    spec.sectionName !== undefined &&
    (typeof spec.sectionName !== "string" || !spec.sectionName.trim())
  ) {
    throw new TypeError("panel sectionName must be a non-empty string");
  }
  if (spec.headingAction !== undefined) {
    const action = spec.headingAction;
    if (!action || typeof action !== "object") {
      throw new TypeError("panel headingAction must be an object");
    }
    if (typeof action.label !== "string" || !action.label.trim()) {
      throw new TypeError("panel headingAction.label must be a non-empty string");
    }
    if (!isSafeRelativeHref(action.href)) {
      throw new TypeError("panel headingAction.href must be a safe root-relative path");
    }
    if (action.className !== undefined && typeof action.className !== "string") {
      throw new TypeError("panel headingAction.className must be a string");
    }
    if (
      action.viewId !== undefined &&
      (typeof action.viewId !== "string" || !action.viewId.trim())
    ) {
      throw new TypeError("panel headingAction.viewId must be a non-empty string");
    }
    if (action.fragment !== undefined && typeof action.fragment !== "string") {
      throw new TypeError("panel headingAction.fragment must be a string");
    }
  }
  if (spec.classifyError !== undefined && typeof spec.classifyError !== "function") {
    throw new TypeError("panel classifyError must be a function");
  }
}

/** @param {PanelDescriptor} left @param {PanelDescriptor} right */
export function comparePanels(left, right) {
  return (
    PLACEMENT_ORDER[left.placement] - PLACEMENT_ORDER[right.placement] ||
    (left.order ?? 0) - (right.order ?? 0) ||
    left.id.localeCompare(right.id)
  );
}

/** @param {MetabrowserPublicSdk} _mb */
export function createFolderOverviewRegistry(_mb) {
  const generic = window.MetabrowserContributionRegistry.createContributionRegistry(
    /** @type {{validate: (id: string, spec: PanelSpec) => void, compare: (left: PanelDescriptor, right: PanelDescriptor) => number}} */ ({
      validate(id, spec) {
        validatePanelId(id);
        validatePanelSpec(spec);
      },
      compare: comparePanels,
    }),
  );
  return Object.freeze({
    registerPanel: generic.register,
    listPanels: generic.list,
  });
}
