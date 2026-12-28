import { notFound } from "next/navigation";
import { connection } from "next/server";
import LabShell from "./LabShell";

export default async function Lab() {
  await connection();
  if (
    process.env.DAYBITES_LAB !== "1" ||
    process.env.DAYBITES_DB_PATH !== "data/lab.sqlite"
  )
    notFound();
  return <LabShell />;
}
