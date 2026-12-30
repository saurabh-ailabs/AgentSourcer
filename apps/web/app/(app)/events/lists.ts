import { formLists } from "../jobs/lists";

// The event sheet picks from the same lists as the job form, plus who I am.
export async function eventLists(me: string) {
  return { ...(await formLists()), me };
}
