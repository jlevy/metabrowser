// Built-in folder view and Overview contribution registration.

import { createCategoryPalette } from "./category-palette.js";
import { createFileOverviewPanel } from "./file-overview-panel.js";
import { createOverviewView } from "./overview.js";
import { createFolderOverviewRegistry } from "./overview-registry.js";
import { createReadmePanel } from "./readme-panel.js";
import { createRepoPulsePanel, createRepoRecentActivityPanel } from "./repo-pulse-panel.js";
import { createFolderRollupControls } from "./rollup-controls.js";
import { createFolderRollupProjectionPool } from "./rollup-projection.js";
import { registerTreemap } from "./treemap.js";

const mb = window.metabrowser;
if (!mb) {
  throw new Error("metabrowser folder plugin: SDK is unavailable");
}

// One palette for the page: a family's color is declared on the shared SDK
// taxonomy, so it does not depend on which folder is open or which panels
// happen to be mounted.
const palette = createCategoryPalette((key) => mb.fileTypes.distributionColor(key));
const registry = createFolderOverviewRegistry(mb);
const rollupControls = createFolderRollupControls(mb);
const rollupProjectionPool = createFolderRollupProjectionPool();
mb.folderOverview = registry;
registry.registerPanel("repo.pulse", createRepoPulsePanel(mb));
registry.registerPanel("repo.recent-activity", createRepoRecentActivityPanel(mb));
registry.registerPanel(
  "folder.file-overview",
  createFileOverviewPanel(mb, palette, rollupProjectionPool, rollupControls),
);
registry.registerPanel("folder.readme", createReadmePanel(mb));
mb.registerView("folder", "overview", createOverviewView(mb, registry));
mb.registerView("folder", "pulse", {
  render: async (container, ctx) => {
    const mod = await import("./pulse-view.js");
    return mod.renderPulseView(container, ctx, mb);
  },
});
mb.registerView("folder", "activity", {
  render: async (container, ctx) => {
    const mod = await import("./activity-view.js");
    return mod.renderActivityView(container, ctx, mb);
  },
});
mb.registerView("folder", "contributors", {
  render: async (container, ctx) => {
    const mod = await import("./contributors-view.js");
    return mod.renderContributorsView(container, ctx, mb);
  },
});
registerTreemap(mb, palette, rollupControls);
