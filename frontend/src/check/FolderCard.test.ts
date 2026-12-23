import { expect, test } from "vitest";
import { folderTracksColumns } from "../shell/copy.ts";

test("a folder planned from a bank's offer heads its tracks' amounts as amounts, not balances", () => {
  expect(folderTracksColumns(true)).toEqual([
    "#",
    "מסלול",
    "ריבית",
    "סכום",
    "עד",
    "החזר חודשי",
    "כולל ריבית",
  ]);
  expect(folderTracksColumns(false)[3]).toBe("יתרה");
});
