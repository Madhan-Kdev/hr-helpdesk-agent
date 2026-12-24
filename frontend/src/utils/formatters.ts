export function formatTimestamp(date: Date | null): string {
  if (!date) {
    return "Not checked yet";
  }
  return date.toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}
