---
cwd: ../..
sandbox: false
---
# Golden Test: The Pull Requests Page Under a Filter

Under a filter or an order of the reader’s choice, the Pull requests page shows a window
of the saved list that the server answers, beside the list itself.
That answer speaks only for the rows saved when it was read, so while the list is
loading, is being read again, lacks a field, or cannot be reached, “none matches” would
be said of rows nobody has read (mb-uuta).
This browserless session runs the production module that decides when the window is read
and what may be said of it, `builtin_plugins/github/filtered-pulls.js`, over a stand-in
for the list and its route.

Each step gives what it `asks` the server for, if anything, and what the page shows
then: its `header`, its `list`, and its `status` and `foot` where they show something.
`loading` is a list nobody has saved, read page by page: a count is a lower bound,
“34+”, until the list is whole, and none of the rows so far is no count.
`earlier_version` is a list whose rows lack a field the filter reads, which is not known
until they are read again.
`none` is what must hold before none may be said to match.
`route_fails` is a route that raises while the list answers, which reaches the browser
as a 200 of another type, and `route_fails_alike` is whether each other form of that
failure gives the same steps.
`failed_over_empty_list` is a failed initial Closed filter over an empty Open list,
where the open tab’s empty sentence must not show beneath the failure status.
`server_stops` is a server that answers neither.
`more` is Load more, `many_rows` is more rows than one read may ask for, and
`another_filter` keeps the rows of the last one on screen until the next is answered.

`walk` puts random events through the same window.
It counts the reads that ran at once, those that failed and were followed by another at
once, the walks that read more often than something asked them to, those that ended with
no answer, the rows at rest that were older than the list, and what the page said that
was not true of the catalog its rows were read from, or that kept back a failed read of
its own and the Retry that reads it again, beside how often each thing was said, as
`failure_beside_the_lists` for a failed read while the list says a failure of its own.

```console
$ node tests/dom/github-filtered-pulls-session.js
{
  "loading": [
    {"when":"opened on a list nobody has saved","asks":["state=open&label=bug&limit=100"],"header":"Refreshing…","list":"skeleton"},
    {"when":"nothing is saved to filter","header":"Refreshing…","list":"skeleton"},
    {"when":"the list is checked and has not moved","header":"Refreshing…","list":"skeleton"},
    {"when":"2 of 242 are saved, neither a bug","asks":["state=open&label=bug&limit=100"],"header":"Refreshing…","list":"skeleton"},
    {"when":"100 are saved, older ones, which move no row","asks":["state=open&label=bug&limit=100"],"header":"Refreshing…","list":"skeleton"},
    {"when":"they are read","header":"33+ matching pull requests · Refreshing…","list":"33 rows, #240 to #144"},
    {"when":"two more pages land during one read","asks":["state=open&label=bug&limit=100"],"header":"33+ matching pull requests · Refreshing…","list":"33 rows, #240 to #144"},
    {"when":"what landed meanwhile is read once it ends","header":"66+ matching pull requests · Refreshing…","list":"66 rows, #240 to #45"},
    {"when":"the list is whole","asks":["state=open&label=bug&limit=100"],"header":"80 matching pull requests","list":"80 rows, #240 to #3"},
    {"when":"a check of a whole list","header":"80 matching pull requests","list":"80 rows, #240 to #3"}
  ],
  "earlier_version": [
    {"when":"a milestone, while the list is read again","asks":["state=open&milestone=v1&limit=100"],"header":"Refreshing…","list":"skeleton"},
    {"when":"some rows are read again","asks":["state=open&milestone=v1&limit=100"],"header":"Refreshing…","list":"skeleton"},
    {"when":"reading stops part way","header":"","list":"Milestones have not been fetched for every pull request. [Clear filters]"},
    {"when":"GitHub cannot be reached","header":"","list":"Milestones have not been fetched for every pull request. [Clear filters]","status":"Could not reach GitHub. Showing the pull requests last loaded. [Retry]"},
    {"when":"three fields the rows lack","asks":["state=open&assignee=ada&milestone=v1&review=approved&limit=100"],"header":"","list":"Assignees, milestones, and review decisions have not been fetched for every pull request. [Clear filters]","status":"Could not reach GitHub. Showing the pull requests last loaded. [Retry]"},
    {"when":"an order, with no filter to clear","asks":["state=open&sort=comments&limit=100"],"header":"","list":"Comment counts have not been fetched for every pull request.","status":"Could not reach GitHub. Showing the pull requests last loaded. [Retry]"},
    {"when":"a filter the saved rows do answer","asks":["state=open&label=bug&limit=100"],"header":"13 matching pull requests","list":"13 rows, #39 to #3","status":"Could not reach GitHub. Showing the pull requests last loaded. [Retry]"},
    {"when":"the milestone again, and reading goes on","asks":["state=open&milestone=v1&limit=100"],"header":"Refreshing…","list":"skeleton"},
    {"when":"every row is read again","asks":["state=open&milestone=v1&limit=100"],"header":"10 matching pull requests","list":"10 rows, #40 to #4"}
  ],
  "none": [
    {"when":"answered before the list itself, from a stale one","asks":["state=open&label=nosuch&limit=100"],"header":"Refreshing…","list":"skeleton"},
    {"when":"a whole list that is current","header":"0 matching pull requests","list":"No pull requests match the current filters. [Clear filters]"},
    {"when":"which a job reads again","header":"0 matching pull requests · Refreshing…","list":"No pull requests match the current filters. [Clear filters]"},
    {"when":"it is stale by then","header":"Refreshing…","list":"skeleton"},
    {"when":"the refresh ends and the filter is read again","asks":["state=open&label=nosuch&limit=100"],"header":"0 matching pull requests","list":"No pull requests match the current filters. [Clear filters]"},
    {"when":"still none","header":"0 matching pull requests","list":"No pull requests match the current filters. [Clear filters]"},
    {"when":"GitHub cannot be reached","header":"0 matching pull requests","list":"No pull requests match the current filters. [Clear filters]","status":"Could not reach GitHub. Showing the pull requests last loaded. [Retry]"},
    {"when":"which Cloud Status alone says, and it is tried again","header":"0 matching pull requests · Refreshing…","list":"No pull requests match the current filters. [Clear filters]"},
    {"when":"nor can the rest of the list","asks":["state=open&label=nosuch&limit=100"],"header":"","list":"No pull requests fetched so far match the current filters. [Clear filters]","status":"Could not reach GitHub. Showing the pull requests last loaded. [Retry]"},
    {"when":"nor anything at all","asks":["state=open&label=nosuch&limit=100"],"header":"","list":"","status":"Could not reach GitHub. [Retry]"},
    {"when":"a server with no GitHub repository","header":"","list":"This server serves no GitHub repository."}
  ],
  "route_fails": [
    {"when":"the first read fails before the list is heard of","asks":["state=open&label=bug&limit=100"],"header":"Refreshing…","list":"","status":"The list could not be loaded. [Retry]"},
    {"when":"six checks of a list that does not move","header":"","list":"","status":"The list could not be loaded. [Retry]"},
    {"when":"Retry, pressed twice","asks":["state=open&label=bug&limit=100"],"header":"","list":"skeleton","status":"The list could not be loaded. [Retry, busy]"},
    {"when":"it is answered","header":"600 matching pull requests","list":"100 rows, #1800 to #1503","foot":"[Load more]"},
    {"when":"the list moves twice, and the one read for it fails","asks":["state=open&label=bug&limit=100"],"header":"600 matching pull requests","list":"100 rows, #1800 to #1503","status":"The list could not be loaded. Showing the pull requests last loaded. [Retry]","foot":"[Load more]"},
    {"when":"six checks after that","header":"600 matching pull requests","list":"100 rows, #1800 to #1503","status":"The list could not be loaded. Showing the pull requests last loaded. [Retry]","foot":"[Load more]"},
    {"when":"it moves again","asks":["state=open&label=bug&limit=100"],"header":"600 matching pull requests","list":"100 rows, #1800 to #1503","foot":"[Load more]"},
    {"when":"Load more fails","asks":["state=open&label=bug&limit=100&after=3/1503"],"header":"600 matching pull requests","list":"100 rows, #1800 to #1503","status":"The list could not be loaded. Showing the pull requests last loaded. [Retry]","foot":"[Load more]"},
    {"when":"six checks after Load more","header":"600 matching pull requests","list":"100 rows, #1800 to #1503","status":"The list could not be loaded. Showing the pull requests last loaded. [Retry]","foot":"[Load more]"},
    {"when":"Load more again","asks":["state=open&label=bug&limit=200"],"header":"600 matching pull requests","list":"200 rows, #1800 to #1203","foot":"[Load more]"}
  ],
  "route_fails_alike": {"thrown":true,"refused":true},
  "failed_over_empty_list": [
    {"when":"the first read fails over an empty open list","asks":["state=closed&label=bug&limit=100"],"header":"","list":"","status":"The list could not be loaded. [Retry]"},
    {"when":"the open list is checked again","header":"","list":"","status":"The list could not be loaded. [Retry]"}
  ],
  "server_stops": [
    {"when":"opened","asks":["state=open&label=bug&limit=100"],"header":"","list":"skeleton"},
    {"when":"it is answered","header":"13 matching pull requests","list":"13 rows, #39 to #3"},
    {"when":"the list moves, and the read for it has no answer","asks":["state=open&label=bug&limit=100"],"header":"13 matching pull requests","list":"13 rows, #39 to #3","status":"The server did not answer. Showing the pull requests last loaded. [Retry]"},
    {"when":"nor has the list","header":"13 matching pull requests","list":"13 rows, #39 to #3","status":"The server did not answer. Showing the pull requests last loaded. [Retry]"},
    {"when":"the list answers again","asks":["state=open&label=bug&limit=100"],"header":"13 matching pull requests","list":"13 rows, #39 to #3","status":"The server did not answer. Showing the pull requests last loaded. [Retry, busy]"},
    {"when":"so the filter is read once more","header":"13 matching pull requests","list":"13 rows, #39 to #3"},
    {"when":"the list stops first, during a read, which has no answer either","asks":["state=open&label=bug&limit=100"],"header":"13 matching pull requests","list":"13 rows, #39 to #3","status":"The server did not answer. Showing the pull requests last loaded. [Retry]"},
    {"when":"the list is back","asks":["state=open&label=bug&limit=100"],"header":"13 matching pull requests","list":"13 rows, #39 to #3","status":"The server did not answer. Showing the pull requests last loaded. [Retry, busy]"},
    {"when":"and so is the filter","header":"13 matching pull requests","list":"13 rows, #39 to #3"},
    {"when":"the list goes and comes with these rows still its own","header":"13 matching pull requests","list":"13 rows, #39 to #3"}
  ],
  "more": [
    {"when":"opened on 600 that match","asks":["state=open&label=bug&limit=100"],"header":"600 matching pull requests","list":"100 rows, #1800 to #1503","foot":"[Load more]"},
    {"when":"Load more","asks":["state=open&label=bug&limit=100&after=0/1503"],"header":"600 matching pull requests","list":"100 rows, #1800 to #1503","foot":"[Load more, busy]"},
    {"when":"the next hundred","header":"600 matching pull requests","list":"200 rows, #1800 to #1203","foot":"[Load more]"},
    {"when":"the list moves","asks":["state=open&label=bug&limit=200"],"header":"600 matching pull requests","list":"200 rows, #1800 to #1203","foot":"[Load more]"},
    {"when":"Load more, while it is read again","header":"600 matching pull requests","list":"200 rows, #1800 to #1203","foot":"[Load more, busy]"},
    {"when":"the rows held, then the next hundred","asks":["state=open&label=bug&limit=100&after=1/1203"],"header":"600 matching pull requests","list":"300 rows, #1800 to #903","foot":"[Load more]"},
    {"when":"the list moves, and the read for it has no answer","asks":["state=open&label=bug&limit=300"],"header":"600 matching pull requests","list":"300 rows, #1800 to #903","status":"The server did not answer. Showing the pull requests last loaded. [Retry]","foot":"[Load more]"},
    {"when":"Load more, from the top, since those held are no longer the list's","asks":["state=open&label=bug&limit=400"],"header":"600 matching pull requests","list":"400 rows, #1800 to #603","foot":"[Load more]"},
    {"when":"Load more, which has no answer","asks":["state=open&label=bug&limit=100&after=2/603"],"header":"600 matching pull requests","list":"400 rows, #1800 to #603","status":"The server did not answer. Showing the pull requests last loaded. [Retry]","foot":"[Load more]"},
    {"when":"the list goes, and comes back as it was","asks":["state=open&label=bug&limit=500"],"header":"600 matching pull requests","list":"400 rows, #1800 to #603","status":"The server did not answer. Showing the pull requests last loaded. [Retry, busy]","foot":"[Load more, busy]"},
    {"when":"so all that was wanted is read once more","header":"600 matching pull requests","list":"500 rows, #1800 to #303","foot":"[Load more]"},
    {"when":"the list moves under a page, so all are read from the top","asks":["state=open&label=bug&limit=100&after=2/303","state=open&label=bug&limit=600"],"header":"600 matching pull requests","list":"600 rows, #1800 to #3"},
    {"when":"which is what the list then says","header":"600 matching pull requests","list":"600 rows, #1800 to #3"}
  ],
  "many_rows": [
    {"when":"Load more, eleven times","asks":12,"header":"1666 matching pull requests","list":"1200 rows, #4998 to #1401","foot":"[Load more]"},
    {"when":"the list moves","asks":["state=open&label=bug&limit=1000","state=open&label=bug&limit=200&after=1/2001"],"header":"1666 matching pull requests","list":"1200 rows, #4998 to #1401","foot":"[Load more]"},
    {"when":"the list moves again between the two pages","asks":["state=open&label=bug&limit=1000","state=open&label=bug&limit=200&after=2/2001"],"header":"1666 matching pull requests","list":"1000 rows, #4998 to #2001","foot":"[Load more]"},
    {"when":"and is read once more","asks":["state=open&label=bug&limit=1000","state=open&label=bug&limit=200&after=3/2001"],"header":"1666 matching pull requests","list":"1200 rows, #4998 to #1401","foot":"[Load more]"}
  ],
  "another_filter": [
    {"when":"bugs","asks":["state=open&label=bug&limit=100"],"header":"13 matching pull requests","list":"13 rows, #39 to #3"},
    {"when":"the same filter, drawn closer","header":"13 matching pull requests","list":"13 rows, #39 to #3"},
    {"when":"a milestone is chosen","asks":["state=open&milestone=v1&limit=100"],"header":"(mark)","list":"13 rows, #39 to #3"},
    {"when":"and another filter before it answers","asks":["state=open&label=nosuch&limit=100"],"header":"(mark)","list":"13 rows, #39 to #3"},
    {"when":"the milestone's answer comes too late","header":"(mark)","list":"13 rows, #39 to #3"},
    {"when":"the last one chosen answers","header":"0 matching pull requests","list":"No pull requests match the current filters. [Clear filters]"},
    {"when":"bugs, then a milestone that has no answer","asks":["state=open&label=bug&limit=100","state=open&milestone=v1&limit=100"],"header":"","list":"","status":"The server did not answer. [Retry]"},
    {"when":"the filters are cleared","open":false}
  ],
  "walk": {"walks":200,"events":8000,"reads":2352,"most_at_once":1,"failed":599,"hasty":0,"unasked":0,"unended":0,"behind":0,"untrue":0,"said":{"count":4580,"at_least":5717,"none":1175,"unknown":167,"pending":1120,"failure":3358,"failure_beside_the_lists":759}},
  "contract": {"most_rows_a_read":1000,"fields":["assignee","milestone","review","comments","reactions"]}
}
? 0
```
