// Match only the version suffix set by Android wrappers older than Beta 4.
export function requiredUpgrade(ua: string | null) {
  const match = /(?:^|\s)DayBitesAndroid\/1\.0\.0-beta([123])(?:\s|$)/.exec(
    ua ?? "",
  );
  return match ? (Number(match[1]) as 1 | 2 | 3) : null;
}
