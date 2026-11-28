/** Specialty and in-the-hoop: patches and applique sets. */
import "../canvas/openEdgesTool"; // choosing an applique's open edges, registered when the app loads
import { registerCommands } from "../commands";
import { PatchDialog } from "../components/PatchDialog";
import { registerDialog } from "../dialogs";
import { appliqueFromSelection } from "../feat/applique";
import { openPatch } from "../feat/patch";
import { useStore } from "../store";

const engineReady = () => useStore.getState().engine !== null;

registerDialog("patch", PatchDialog);
registerCommands([
  { id: "tool.patch", title: "Make a patch…", shortcut: "Alt+Shift+C", run: openPatch, enabled: engineReady },
  { id: "applique.fromSelection", title: "Make an applique from the selection", shortcut: "Alt+Shift+Q", run: () => void appliqueFromSelection(), enabled: engineReady },
]);
