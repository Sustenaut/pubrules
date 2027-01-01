Feature: A registry or a download is read again when the connection drops
  One dropped connection cost a repository its whole nightly. Only a failed
  connection or a failing server is asked again: any other answer stands.

  Scenario Outline: <what> is read again after a dropped connection
    Given a server whose first 2 answers are a dropped connection, then "{}"
    When pubrules reads <what>
    Then it has "{}" after 3 requests and pauses of 2 and 10 seconds

    Examples:
      | what                   |
      | a registry's page      |
      | a page for the nightly |
      | a pinned binary        |

  Scenario: A file's sha256 is of the whole file when the first try broke off
    Given a server whose first 1 answers are half the file, then "demo"
    When pubrules reads a file's sha256
    Then it has the sha256 of "demo" after 2 requests

  Scenario: A server that fails is asked again
    Given a server whose first 1 answers are 503, then "{}"
    When pubrules reads a registry's page
    Then it has "{}" after 2 requests

  Scenario: What the server says it doesn't have is an answer
    Given a server whose first 3 answers are 404, then "{}"
    When pubrules reads a registry's page
    Then it fails with "HTTP Error 404" after 1 requests

  Scenario: A connection that keeps dropping stops it
    Given a server whose first 3 answers are a dropped connection, then "{}"
    When pubrules reads a registry's page
    Then it fails with "closed connection without response" after 3 requests

  Scenario: A file that isn't there is an answer
    When pubrules reads the page of a file that isn't there
    Then it fails with "No such file" after 0 requests
