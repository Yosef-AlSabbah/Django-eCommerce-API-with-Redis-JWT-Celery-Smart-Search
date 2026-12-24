# Changelog

All notable changes to this project are documented in this file. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Security

- The product chat history (`GET /api/v1/chat/<product_id>/`) returns only the messages that the
  requesting user sent or received. Reported and fixed by Peter Wilfahrt
  ([@p-w](https://github.com/p-w), [pw.is](https://pw.is)).
- Live chat messages are delivered only to their sender and their recipient, and a seller can write
  only to people who contacted them about the product or ordered it.

### Fixed

- Sellers receive live messages from buyers. Before, a seller's connection never joined the rooms of
  their buyers.
- Chat messages are saved before they are delivered, so a message that could not be saved is no
  longer shown to the other side.
- Malformed chat payloads get an error message instead of closing the connection.

### Changed

- Live chat events also contain `recipient` and `message_id`.
- Continuous integration runs without repository secrets, so it also works for pull requests from
  forks.
