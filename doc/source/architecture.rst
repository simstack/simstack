.. _architecture:

SimStack Architecture
=====================

The Next.js UI uses the FastAPI Server to publish workflows, configure runs
and inspect results. Server owns authentication, catalogue publication and the
task lifecycle. Each workspace has a MongoDB database for scientific records,
task history, model and node definitions, and references to stored objects.
Server stores published files, large table payloads and dataset membership
pages in an S3-compatible object store.

Runners execute work on registered resources. They use resource-scoped API
credentials to poll Server for work and control commands, report progress,
and publish scientific values. Server issues signed URLs for file transfers
between browsers or Runners and object storage. Server owns the MongoDB and
object storage credentials. Workflow code receives an execution-scoped API
client for its assigned task.

Git source and Python environments
----------------------------------

Server tracks one branch per workflow repository and publishes one repository
version per full Git SHA. Discovery records models and nodes for that version.
The active version supplies the Submit picker and Model Inspector. Jobs carry
their saved repository revision and can still use its historical definitions.

A Runner prepares the exact source and Python package selection for the
assigned revision. The preparation cache is tied to the pinned source,
selected dependency groups and installed Core build. Server records the
resolved environment for each execution attempt and scopes result reuse to
compatible environments. Publishing a new revision or changing a Runner
default affects future launches. Existing runs retain their saved source
revision and package settings.

See :ref:`installation` for registering a Runner and :ref:`using-gui-section`
for using the UI.
