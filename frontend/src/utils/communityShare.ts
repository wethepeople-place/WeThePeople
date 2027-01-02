// Keep the PoliticsGram link as the preview target when pasting into Facebook.
export function communityDescription(body: string) {
  return body.replace(/https?:\/\/\S+/gi, '').trim();
}

export function communityClipboardText(body: string, url: string) {
  const description = communityDescription(body);
  return description ? `${description}\n\n${url}` : url;
}
