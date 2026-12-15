import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

import { registerLocalModelStatus } from "./status.ts";

export default function (pi: ExtensionAPI): void {
	registerLocalModelStatus(pi);
}
