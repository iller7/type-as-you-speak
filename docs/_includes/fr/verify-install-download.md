Exécutez chaque commande séparément et arrêtez-vous dès qu'une vérification échoue. Utilisez un [GitHub CLI](https://cli.github.com/) à jour et authentifié, ainsi qu'un répertoire de téléchargement vide. Conservez le tag et le paquet sélectionnés ci-dessus pour toutes ces vérifications.

```sh
gh release verify "$tag" --repo iller7/type-as-you-speak
gh release download "$tag" --repo iller7/type-as-you-speak --pattern SHA256SUMS --pattern "$package"
sha256sum --check --ignore-missing SHA256SUMS
gh release verify-asset "$tag" "./$package" --repo iller7/type-as-you-speak
gh attestation verify "$package" --repo iller7/type-as-you-speak --signer-workflow iller7/type-as-you-speak/.github/workflows/publish.yml --source-ref "refs/tags/$tag" --deny-self-hosted-runners
```

La somme de contrôle confirme des octets identiques ; les vérifications de release et d'attestation confirment l'appartenance de l'artefact à la release ainsi que le dépôt et le workflow qui l'ont produite. Elles n'établissent ni la compatibilité bureau ni la compatibilité GPU. Voir [la vérification des artefacts](distribution.md) pour la frontière complète de provenance.