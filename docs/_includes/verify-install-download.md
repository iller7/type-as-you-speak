Run each command separately and stop on any verification failure. Use a current authenticated [GitHub CLI](https://cli.github.com/) and an empty download directory. Keep the tag and package selected above for all these checks.

```sh
gh release verify "$tag" --repo iller7/type-as-you-speak
gh release download "$tag" --repo iller7/type-as-you-speak --pattern SHA256SUMS --pattern "$package"
sha256sum --check --ignore-missing SHA256SUMS
gh release verify-asset "$tag" "./$package" --repo iller7/type-as-you-speak
gh attestation verify "$package" --repo iller7/type-as-you-speak --signer-workflow iller7/type-as-you-speak/.github/workflows/publish.yml --source-ref "refs/tags/$tag" --deny-self-hosted-runners
```

The checksum confirms matching bytes; release and attestation checks verify release membership and the producing repository/workflow. These do not establish desktop or GPU compatibility. See [artifact verification](distribution.md#verify-downloaded-artifacts) for the full provenance boundary.
