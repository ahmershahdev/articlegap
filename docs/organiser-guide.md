# Run a WikiProject editing event

## Find articles worth reviewing

1. Enter the English WikiProject name as it appears in WP1, such as `Semantic Web`, and the target edition code,
   such as `ur` for Urdu. Keep the run URL.
2. Wait for the discovery, metadata, and pageview phases to finish. For a self-hosted instance, the
   [run worker](toolforge.md) must be running. Queue times vary with project size and Wikimedia responses.
   A failed run can be retried. A canceled run can be resumed from its saved progress.
3. Review the rank, source article, assessment, views, and score contributions. The default weights are
   50% importance, 30% quality and 20% pageviews. Use filters to match the group's capacity.
4. Check promising candidates on both Wikipedias. A missing language link may reflect an unlinked article,
   a title or scope difference, or an actual gap. Keep the final editorial decision with the group.

Download the result set in CSV, JSON, or wikitext. **View gap history** compares aggregate counts for the
same project and target across completed runs. Interpret a change alongside the assessed scope.

## Set up the work list

1. Sign in with Wikimedia and choose **Create a work list** from the filtered results. Enter a name that
   makes sense to the event participants. The owner becomes the organiser.
2. Copy the **Share link**. Participants can read the list and its notes from the link. Save it for the group
   and keep notes suitable for sharing.
3. Ask participants to sign in and choose **Join as an editor**. **My work lists** shows the lists an account
   organises or has joined.
4. Editors can claim an available item and add a shared note. A claimant can release an item for someone
   else while preserving the note. When two people try to claim it at once, one claim is accepted.
5. Use **Download micro-tasks (CSV)** to offer smaller jobs for leads and infoboxes. Write and publish on Wikipedia
   using its editing interfaces and local content policies.

## Check progress

Open **View progress** for current claims, detected publications, activity by editor and week, and words
added estimates. The publication worker checks for a link to the target Wikipedia from the English article.
The link may need updating after an article is published. The publication checker and its optional revision
collector run separately from the web application.

English and Urdu interface controls keep the current page. You can use either interface for any target edition.
