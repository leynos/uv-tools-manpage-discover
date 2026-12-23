Feature: Synchronize manuals shipped by uv tools
  Scenario: Installation and removal
    Given a tool with a section one manual
    When the installer runs twice
    Then the manual is linked once
    When the tool is uninstalled and the installer runs
    Then the managed link disappears
