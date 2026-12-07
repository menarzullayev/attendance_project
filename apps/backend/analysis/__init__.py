"""Offline accuracy analysis (decision 0001.A7).

Runs on the faceid server as a nightly job, never inside the worker: copies the
production DB (read-only use), re-runs the production face pipeline over every
stored snapshot frame, and writes faces, suspicious cases, clusters and an
accuracy report into a separate analysis.db that the review dashboard reads.
"""
