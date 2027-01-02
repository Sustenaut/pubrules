Feature: A repository's GitHub environments and release labels are what its pubrules.json says
  GitHub makes an environment with no rules when a job names one that is not there, so one
  deleted or opened by hand would hold nothing back. src/pubrules/environments.py derives
  most of them from blocks pubrules.json has, and `pubrules protect` reports each that
  differs, and with --environments puts it back.

  @rule:environments.declared
  Rule: The environments follow from the blocks that need them, and the protect block's own come over those

  Scenario Outline: A block that publishes declares its environment
    When I read the environments of a pubrules.json '<config>', whose labels release "<packages>"
    Then they are '<environments>'

    Examples:
      | config | packages | environments |
      | {"kind": "rust"} | | {} |
      | {"crates": {"crates_io": true}} | | {"crates-io": {"branches": ["main"], "tags": ["v*"], "reviewers": []}} |
      | {"crates": {"crates_io": false}} | | {} |
      | {"wheel": {"pypi": true}} | | {"pypi": {"branches": ["main"], "tags": ["v*"], "reviewers": []}} |
      | {"wheel": false, "crates": false} | | {} |
      | {"ci": {"release": {"label": true}}} | tool | {"release-tool": {"branches": ["main"], "tags": [], "reviewers": ["package-release-squad"], "admins_bypass": false}} |
      | {"ci": {"release": {"app-environment": "release-app"}}} | | {"release-app": {"branches": ["main"], "tags": [], "reviewers": [], "admins_bypass": false}} |
      | {"protect": {"environments": {"release-wave": {"branches": ["main"], "reviewers": ["a"]}, "live": {"branches": ["main"]}}}} | | {"live": {"branches": ["main"]}, "release-wave": {"branches": ["main"], "reviewers": ["a"], "admins_bypass": false}} |
      | {"protect": {"environments": {"release-wave": {"branches": ["main"], "reviewers": ["a"], "admins_bypass": true}}}} | | {"release-wave": {"branches": ["main"], "reviewers": ["a"], "admins_bypass": true}} |
      | {"wheel": {"pypi": true}, "protect": {"environments": {"pypi": {"branches": ["main"]}}}} | | {"pypi": {"branches": ["main"]}} |
      | {"protect": {"environments": {"release-app": {"branches": ["main"], "tags": [], "reviewers": []}}}} | | {"release-app": {"branches": ["main"], "tags": [], "reviewers": [], "admins_bypass": false}} |
      | {"wheel": {"pypi": true}, "protect": {"environments": {"PyPI": {"branches": ["main"]}}}} | | {"PyPI": {"branches": ["main"]}} |

  Scenario Outline: A protect block's environments that are not sound are refused
    When I read the protect block's environments '<block>'
    Then they are refused because "<reason>"

    Examples:
      | block | reason |
      | ["pypi"] | is an object of environments by name |
      | {"a/b": {"branches": ["main"]}} | is not an environment's name |
      | {"live": ["main"]} | is an object of branches, tags, reviewers and admins_bypass |
      | {"live": {"branches": ["main"], "wait": 5}} | is an object of branches, tags, reviewers and admins_bypass |
      | {"live": {}} | names no branch or tag, so any could use it |
      | {"live": {"branches": ["*"]}} | branches are exact names, with no pattern |
      | {"live": {"branches": ["release/*"]}} | branches are exact names, with no pattern |
      | {"live": {"branches": "main"}} | branches are exact names, with no pattern |
      | {"live": {"tags": ["*"]}} | tags are patterns that begin with v |
      | {"live": {"branches": ["main"], "reviewers": ["@o/Squad"]}} | reviewers are teams, each by its slug |
      | {"live": {"branches": ["main"], "reviewers": ["a", "b", "c", "d", "e", "f", "g"]}} | more than 6 reviewers |
      | {"live": {"branches": ["main"], "admins_bypass": "no"}} | admins_bypass is true or false |
      | {"live": {"branches": ["main"]}, "Live": {"branches": ["main"]}} | Live, live are one environment to GitHub |
      | {"release-wave": {"branches": ["main"]}} | approves releases, so it names its reviewers |

  Scenario: The release app's environment approves nothing, so a protect block may declare it without reviewers
    When I read the protect block's environments '{"release-app": {"branches": ["main"]}}'
    Then they are sound

  Scenario Outline: An environment takes tags only where the release tags are kept
    When I read the protect block of a "<kind>" repository '<block>'
    Then it is refused because "<reason>"

    Examples:
      | kind | block | reason |
      | utility | {"checks": ["build"], "tags": false, "environments": {"live": {"tags": ["v*"]}}} | takes tags, which nobody keeps here |
      | content | {"checks": ["build"], "environments": {"live": {"tags": ["v*"]}}} | takes no tags in a content repository |

  @rule:environments.converge
  Rule: An environment is put back to its declaration, closed before it is opened to its refs, and none is deleted

  Scenario: A missing environment is made to take only its refs
    When I bring "o/site" to '{"wheel": {"pypi": true}}'
    Then every environment and label is as declared
    And the report says "o/site: environment pypi created, for branch main, tag v*"
    And the report says "send any it should have again (./pubsec)"
    And GitHub was sent, in order:
      | request |
      | PUT repos/o/site/environments/pypi |
      | POST repos/o/site/environments/pypi/deployment-branch-policies |
      | POST repos/o/site/environments/pypi/deployment-branch-policies |
    And the environment was sent with only named refs and the reviewers ""

  Scenario: A ref it lacks is added, and one it should not take is removed and named
    Given GitHub's environment "crates-io" in "o/site" takes "tag v*, branch dev"
    When I bring "o/site" to '{"crates": {"crates_io": true}}'
    Then every environment and label is as declared
    And the report says "o/site: environment crates-io put back"
    And the report says "was: it does not take branch main"
    And the report says "was: it also takes branch dev"
    And GitHub was sent, in order:
      | request |
      | POST repos/o/site/environments/crates-io/deployment-branch-policies |
      | DELETE repos/o/site/environments/crates-io/deployment-branch-policies/* |

  Scenario: An environment opened by hand asks for the squad's approval again
    Given GitHub's environment "release-wave" in "o/site" takes any ref, still lists "branch main, branch dev", waits 5 minutes, and "someone" approves
    When I bring "o/site" to '{"protect": {"environments": {"release-wave": {"branches": ["main"], "reviewers": ["package-release-squad"]}}}}'
    Then every environment and label is as declared
    And the report says "was: package-release-squad does not have to approve"
    And the report says "was: the person someone may approve"
    And the report says "was: who starts a run may not approve it"
    And the report says "was: it waits 5 minutes"
    And the report says "was: it takes any branch or tag"
    And the report says "was: it still listed branch dev"
    And GitHub was sent, in order:
      | request |
      | PUT repos/o/site/environments/release-wave |
      | DELETE repos/o/site/environments/release-wave/deployment-branch-policies/* |
    And the environment was sent with only named refs and the reviewers "package-release-squad"
    And administrators skipping its rules was sent as "false", as it was

  Scenario: An administrator may skip the reviewers only where the declaration lets them
    Given GitHub's environment "release-wave" in "o/site" takes any protected branch, and lets administrators skip its rules
    When I bring "o/site" to '{"protect": {"environments": {"release-wave": {"branches": ["main"], "reviewers": ["package-release-squad"], "admins_bypass": false}}}}'
    Then every environment and label is as declared
    And the report says "was: an administrator may skip its rules"
    And the report says "was: it takes any protected branch"
    And administrators skipping its rules was sent as "false"

  Scenario: An environment made by hand in other capitals is the same environment
    Given GitHub's environment "PyPI" in "o/site" takes "tag v*, branch main, branch dev", and administrators may not skip its rules
    When I bring "o/site" to '{"wheel": {"pypi": true}}'
    Then every environment and label is as declared
    And the report says "o/site: environment pypi put back"
    And the report says "was: it also takes branch dev"
    And the report does not say "does not declare"
    And GitHub was sent, in order:
      | request |
      | DELETE repos/o/site/environments/PyPI/deployment-branch-policies/* |

  Scenario: Where GitHub does not say whether administrators may skip the rules, the report does
    Given GitHub's environment "pypi" in "o/site" takes "tag v*, branch main", and its answer leaves out whether administrators may skip its rules
    When I report how "o/site" differs from '{"protect": {"tags": false}, "wheel": {"pypi": true}}'
    Then every environment and label is as declared
    And the report says "o/site: environment pypi up to date; GitHub does not say whether an administrator may skip its rules"
    And the report says "o/site: environment pypi takes release tags, which nobody keeps here"

  Scenario: A write that fails halfway still says what was found
    Given GitHub's environment "crates-io" in "o/site" takes "tag v*, branch dev", and a branch can't be removed from it
    When I bring "o/site" to '{"crates": {"crates_io": true}}'
    Then an environment or a label is not as declared
    And the report says "o/site: environment crates-io is not, or only partly, put back"
    And the report says "Resource not accessible by integration"
    And the report says "was: it does not take branch main"
    And the report says "was: it also takes branch dev"

  Scenario: An administrator may no longer skip a release's approval, without the block saying so
    Given GitHub's environment "release-site" in "o/site" lets administrators skip its rules
    When I bring "o/site" to '{"ci": {"release": {"label": true}}}'
    Then every environment and label is as declared
    And the report says "o/site: environment release-site put back"
    And the report says "was: an administrator may skip its rules"
    And administrators skipping its rules was sent as "false"
    And the environment was sent with only named refs and the reviewers "package-release-squad"

  Scenario: What is as declared is left as it is, and an undeclared environment's rules are said
    Given "o/site" has the environments its blocks declare, and "github-pages"
    When I bring "o/site" to '{"wheel": {"pypi": true}, "ci": {"release": {"label": true}}}'
    Then every environment and label is as declared
    And the report says "o/site: environment pypi up to date"
    And the report says "o/site: environment release-site up to date"
    And the report says "o/site: label release-site is there"
    And the report says "also has the environment github-pages, which its pubrules.json does not declare"
    And the report says "  it takes branch main"
    And GitHub was sent nothing

  Scenario: Only reporting, nothing is sent
    Given GitHub's environment "crates-io" in "o/site" takes "tag v*", and "pypi" is not there
    When I report how "o/site" differs from '{"crates": {"crates_io": true}, "wheel": {"pypi": true}}'
    Then an environment or a label is not as declared
    And the report says "o/site: environment crates-io differs from what o/site declares"
    And the report says "o/site: environment pypi is not there, so GitHub makes it with no rules when a job names it"
    And GitHub was sent nothing

  Scenario: A team without access can't approve, and the next environment is still put back
    Given "o/site" has no environments, and no team has access to it
    When I bring "o/site" to '{"wheel": {"pypi": true}, "protect": {"environments": {"live": {"branches": ["main"], "reviewers": ["ghosts"]}}}}'
    Then an environment or a label is not as declared
    And the report says "o/site: the team ghosts has no access to the repository, so it can't approve"
    And the report says "o/site: environment pypi created"

  @rule:environments.deploys
  Rule: The environment a service deploys in takes only main, and its deploy workflow says which it is

  Scenario: A service's deploy environment, opened by hand, takes only main again
    Given "o/site"'s deploy workflow calls k8s-deploy.yml, and GitHub's environment "server" takes any branch or tag
    When I bring "o/site" to '{"deploy": {"workflow": "deploy.yml"}}'
    Then every environment and label is as declared
    And the report says "o/site: environment server put back"
    And the report says "was: it takes any branch or tag"
    And the environment was sent with only named refs and the reviewers ""

  Scenario: The deploy workflow may name another environment
    Given "o/site"'s deploy workflow calls k8s-deploy.yml with the environment "production"
    When I report how "o/site" differs from '{"deploy": {"workflow": "deploy.yml"}}'
    Then an environment or a label is not as declared
    And the report says "o/site: environment production is not there"
    And the report does not say "environment server"
    And GitHub was sent nothing

  Scenario: The protect block's own entry comes over the deploy workflow's
    Given "o/site"'s deploy workflow calls k8s-deploy.yml, and GitHub's environment "server" takes "branch main, branch hotfix"
    When I bring "o/site" to '{"deploy": {"workflow": "deploy.yml"}, "protect": {"environments": {"server": {"branches": ["main", "hotfix"]}}}}'
    Then every environment and label is as declared
    And the report says "o/site: environment server up to date"
    And GitHub was sent nothing

  Scenario: A deploy workflow that uses no such environment gets none
    Given "o/site"'s deploy workflow deploys by itself
    When I bring "o/site" to '{"deploy": {"workflow": "deploy.yml"}}'
    Then every environment and label is as declared
    And the report does not say "environment server"
    And GitHub was sent nothing

  Scenario: A deploy workflow that can't be read changes nothing, and the other environments are still put back
    Given "o/site"'s deploy workflow is not there, and its environment "server" takes any branch or tag
    When I bring "o/site" to '{"deploy": {"workflow": "deploy.yml"}, "wheel": {"pypi": true}}'
    Then an environment or a label is not as declared
    And the report says "o/site: the environment it deploys in is not known, as its deploy.yml can't be read"
    And the report says "o/site: environment pypi created"
    And the report does not say "environment server put back"

  Scenario Outline: A deploy workflow that doesn't say its environment is refused
    When I read the deploy environments of a workflow '<workflow>'
    Then they are refused because "<reason>"

    Examples:
      | workflow | reason |
      | {"jobs": {"d": {"uses": "o/pubdeploy/.github/workflows/k8s-deploy.yml@v1", "with": {"environment": "${{ inputs.where }}"}}}} | only its run knows the environment ${{ inputs.where }} |
      | [] | it is no workflow |

  @rule:environments.labels
  Rule: Each package a label releases has its label, where the token may make one

  Scenario: A missing release label is made
    Given "o/site" has its release environment, and no label
    When I bring "o/site" to '{"ci": {"release": {"label": true}}}'
    Then every environment and label is as declared
    And the report says "o/site: label release-site created"
    And GitHub was sent, in order:
      | request |
      | POST repos/o/site/labels |

  Scenario: Only reporting, a missing release label is said
    Given "o/site" has its release environment, and no label
    When I report how "o/site" differs from '{"ci": {"release": {"label": true}}}'
    Then an environment or a label is not as declared
    And the report says "o/site: label release-site is not there, so no pull request can ask for that release"
    And GitHub was sent nothing

  Scenario: A token that may not make a label says so, and fails nothing
    Given "o/site" has its release environment, no label, and a token without Issues write
    When I bring "o/site" to '{"ci": {"release": {"label": true}}}'
    Then every environment and label is as declared
    And the report says "warning: the label release-site is still missing: making it needs Issues write"

  Scenario: GitHub refusing a label for another reason is a failure
    Given "o/site" has its release environment, no label, and GitHub finds the new one not valid
    When I bring "o/site" to '{"ci": {"release": {"label": true}}}'
    Then an environment or a label is not as declared
    And the report says "Validation Failed"

  @rule:environments.unreadable
  Rule: Environments that can't be read are said, and fail only a run asked to keep them

  Scenario: A token that can't read environments fails a run that keeps them
    Given a token that can't read "o/site"'s environments
    When I bring "o/site" to '{"wheel": {"pypi": true}}'
    Then an environment or a label is not as declared
    And the report says "o/site: environments not readable; reading them needs Actions read"
    And GitHub was sent nothing

  Scenario: Only reporting, a token that can't read environments is said
    Given a token that can't read "o/site"'s environments
    When I report how "o/site" differs from '{"wheel": {"pypi": true}}'
    Then every environment and label is as declared
    And the report says "o/site: environments not readable; reading them needs Actions read"
    And GitHub was sent nothing

  Scenario: A token that can't read labels
    Given "o/site" has its release environment, and a token that can't read its labels
    When I bring "o/site" to '{"ci": {"release": {"label": true}}}'
    Then every environment and label is as declared
    And the report says "o/site: label release-site not readable; reading it needs Issues read"
    And GitHub was sent nothing

  Scenario: GitHub failing to say whether a label is there is a failure
    Given "o/site" has its release environment, and GitHub fails when asked for its label
    When I bring "o/site" to '{"ci": {"release": {"label": true}}}'
    Then an environment or a label is not as declared
    And the report says "Server Error"

  Scenario: A release.json that can't be read fails, and the other environments are still put back
    Given "o/site" has no environments, and its release.json is not JSON
    When I bring "o/site" to '{"wheel": {"pypi": true}, "ci": {"release": {"label": true}}}'
    Then an environment or a label is not as declared
    And the report says "o/site: its release.json can't be read"
    And the report says "o/site: environment pypi created"

  Scenario Outline: GitHub that can't be reached, or does not answer, is a failure
    Given the "github" integration <fault>
    When I bring "o/site" to '<config>'
    Then an environment or a label is not as declared
    And the report says "<said>"

    Examples:
      | fault                     | config                               | said                                           |
      | can't be reached          | {"wheel": {"pypi": true}}            | error connecting to api.github.com             |
      | can't be reached          | {"ci": {"release": {"label": true}}} | error connecting to api.github.com             |
      | does not answer in time   | {"wheel": {"pypi": true}}            | o/site: GitHub could not be asked              |
      | does not answer in time   | {"ci": {"release": {"label": true}}} | o/site: GitHub could not be asked              |

  Scenario: A repository that deploys and declares none has its environments' rules said
    When I bring "o/site" to '{"deploy": {"version": 1}}'
    Then every environment and label is as declared
    And the report says "also has the environment live, which its pubrules.json does not declare"
    And the report says "  it takes any branch or tag"
    And the report says "also has the environment server, which its pubrules.json does not declare"
    And the report says "  it takes branch main"
    And the report says "  package-release-squad may approve"
    And the report says "  an administrator may skip its reviewers"
    And the report says "also has the environment staging, which its pubrules.json does not declare"
    And the report says "  it takes no ref"
    And GitHub was sent nothing

  Scenario: Environments nobody declares that can't be read fail nothing
    When I bring "o/site" to '{"deploy": {"version": 1}}'
    Then every environment and label is as declared
    And the report says "o/site: environments not readable; reading them needs Actions read"

  Scenario: A repository that neither declares one nor deploys is not asked about
    When I bring "o/site" to '{"kind": "service"}'
    Then every environment and label is as declared
    And GitHub was sent nothing

  @rule:environments.asked-for
  Rule: protect changes environments only when --environments asks for it

  Scenario: protect only reports them, and succeeds
    Given "o/site" is protected, publishes a wheel, and has no environments
    When I run pubrules "protect" "--yes" "o/site"
    Then it succeeds
    And it prints "o/site: environment pypi is not there"
    And GitHub was sent nothing

  Scenario: protect --check fails on them, and changes nothing
    Given "o/site" is protected, publishes a wheel, and has no environments
    When I run pubrules "protect" "--check" "--environments" "o/site"
    Then it fails
    And it prints "o/site: environment pypi is not there"
    And GitHub was sent nothing

  Scenario: protect --environments puts them back
    Given "o/site" is protected, publishes a wheel, and has no environments
    When I run pubrules "protect" "--yes" "--environments" "o/site"
    Then it succeeds
    And it prints "o/site: environment pypi created, for branch main, tag v*"
