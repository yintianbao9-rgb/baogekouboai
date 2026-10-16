export function getAuthenticatedUser(profile) {
  if (!profile?.success || !profile?.data?.success || !profile?.data?.user) {
    return null
  }
  return profile.data.user
}
