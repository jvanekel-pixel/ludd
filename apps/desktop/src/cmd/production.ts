/** Production: positioning stickers and center-out sewing; a multi-position hoop's fields on the
 *  canvas. */
import "../canvas/hoopPositions";
import { registerCommands } from "../commands";
import { StickersDialog } from "../components/StickersDialog";
import { registerDialog } from "../dialogs";
import { sewCenterOut } from "../feat/centerOut";
import { openStickers } from "../feat/stickers";
import { useStore } from "../store";

registerDialog("stickers", StickersDialog);

const engineReady = () => useStore.getState().engine !== null;
const hasDesign = () => engineReady() && useStore.getState().design !== null;

registerCommands([
  { id: "file.printStickers", title: "Print positioning stickers…", shortcut: "Mod+Alt+K", run: openStickers, enabled: hasDesign },
  { id: "layout.centerOut", title: "Sew from the center out (caps)", shortcut: "Alt+Shift+K", run: () => void sewCenterOut(), enabled: hasDesign },
]);
