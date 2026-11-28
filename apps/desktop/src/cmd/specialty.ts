/** Specialty and in-the-hoop: patches and applique sets. */
import { registerCommands } from "../commands";
import { appliqueFromSelection } from "../feat/applique";
import { openPatch } from "../feat/patch";
import { useStore } from "../store";

const engineReady = () => useStore.getState().engine !== null;

registerCommands([
  { id: "tool.patch", title: "Make a patch…", shortcut: "Alt+Shift+C", run: openPatch, enabled: engineReady },
  { id: "applique.fromSelection", title: "Make an applique from the selection", shortcut: "Alt+Shift+Q", run: () => void appliqueFromSelection(), enabled: engineReady },
]);
