// src/App.jsx
import { useState, useEffect, useRef } from 'react';
import { supabase } from './lib/SupabaseClient';
import { getOnboardingStatus } from './lib/api';
import Landing from './pages/Landing';
import Login from './pages/Login';
import LearnerOnboarding from './pages/LearnerOnboarding';
import MentorOnboarding from './pages/MentorOnboarding';
import MentorDashboard from './pages/MentorDashboard';
import LearnerDashboard from './pages/LearnerDashboard';
import AdminPortal from './pages/AdminPortal';
import { AlertTriangle, Compass, CheckCircle2, RefreshCw } from './components/Icons';

function checkIsRecoveryUrl() {
  const hash = window.location.hash || '';
  const search = window.location.search || '';
  return hash.includes('type=recovery') || search.includes('type=recovery');
}

// App-level state machine:
// 'loading' | 'landing' | 'auth' | 'recovery' | 'onboarding' | 'mentor_onboarding' | 'dashboard'
export default function App() {
  const [appState, setAppState] = useState(() => (checkIsRecoveryUrl() ? 'recovery' : 'loading'));
  const [authConfig, setAuthConfig] = useState({ mode: 'signin', role: 'learner' });
  const [user, setUser] = useState(null);
  const [userProfile, setUserProfile] = useState(null);
  const [career, setCareer] = useState(null);
  const [skills, setSkills] = useState([]);

  // Track recovery mode in ref to immediately block any async bootstrap race condition
  const isRecoveryRef = useRef(checkIsRecoveryUrl());
  const bootstrappedUserIdRef = useRef(null);
  const [bootError, setBootError] = useState(null);
  const [isRecovery, setIsRecovery] = useState(checkIsRecoveryUrl());
  const [isOffline, setIsOffline] = useState(() => (typeof navigator !== 'undefined' ? !navigator.onLine : false));
  const [showOnlineToast, setShowOnlineToast] = useState(false);
  const [checkingNetwork, setCheckingNetwork] = useState(false);

  useEffect(() => {
    let onlineTimer = null;
    const handleOnline = () => {
      setIsOffline(false);
      setShowOnlineToast(true);
      if (onlineTimer) clearTimeout(onlineTimer);
      onlineTimer = setTimeout(() => {
        setShowOnlineToast(false);
      }, 4000);
    };
    const handleOffline = () => {
      setIsOffline(true);
      setShowOnlineToast(false);
    };
    window.addEventListener('online', handleOnline);
    window.addEventListener('offline', handleOffline);
    return () => {
      window.removeEventListener('online', handleOnline);
      window.removeEventListener('offline', handleOffline);
      if (onlineTimer) clearTimeout(onlineTimer);
    };
  }, []);

  const handleManualNetworkCheck = async () => {
    setCheckingNetwork(true);
    try {
      if (!navigator.onLine) {
        setIsOffline(true);
      } else {
        const ping = await fetch(`${import.meta.env.VITE_API_URL || 'http://localhost:8000'}/health`, {
          method: 'GET',
          cache: 'no-store',
        }).catch(() => null);
        if (ping && ping.ok) {
          setIsOffline(false);
          setShowOnlineToast(true);
          setTimeout(() => setShowOnlineToast(false), 4000);
        } else {
          setIsOffline(!navigator.onLine);
        }
      }
    } catch {
      setIsOffline(!navigator.onLine);
    } finally {
      setCheckingNetwork(false);
    }
  };

  useEffect(() => {
    const bootstrap = async (session) => {
      if (isRecoveryRef.current || checkIsRecoveryUrl()) {
        setAppState('recovery');
        return;
      }

      if (!session?.user) {
        bootstrappedUserIdRef.current = null;
        setUser(null);
        setUserProfile(null);
        setCareer(null);
        setSkills([]);
        setAppState('landing');
        return;
      }

      // If this exact user is already bootstrapped, do NOT reset appState to 'loading'
      // when Supabase fires TOKEN_REFRESHED or SIGNED_IN on browser tab focus.
      if (bootstrappedUserIdRef.current === session.user.id) {
        setUser(session.user);
        return;
      }

      bootstrappedUserIdRef.current = session.user.id;
      setUser(session.user);
      setBootError(null);
      setAppState('loading');

      try {
        // Fetch profile and mentor record in parallel
        const [{ data: profile }, { data: mentorData }] = await Promise.all([
          supabase.from('profiles').select('*').eq('id', session.user.id).maybeSingle(),
          supabase.from('mentors').select('id, profile_id, bio, expertise').eq('profile_id', session.user.id).maybeSingle(),
        ]);

        const userEmail = (session.user?.email || '').toLowerCase();
        const rawRole = session.user?.user_metadata?.role || profile?.role;
        const isMentor =
          rawRole === 'mentor' ||
          Boolean(mentorData?.id) ||
          userEmail.startsWith('mentor') ||
          (profile?.full_name || '').toLowerCase().includes('mentor');

        const userRole = isMentor ? 'mentor' : (rawRole || 'learner');
        const resolvedProfile = profile ? { ...profile, role: userRole } : { id: session.user.id, role: userRole };
        setUserProfile(resolvedProfile);

        const isAdmin = userRole === 'admin' || userEmail.startsWith('admin@') || window.location.pathname === '/admin';

        if (isAdmin) {
          setAppState('admin_portal');
          return;
        }

        // Self-heal profile.role if missing in profiles table
        if (isMentor && profile && profile.role !== 'mentor') {
          supabase.from('profiles').update({ role: 'mentor' }).eq('id', session.user.id).then(() => {});
        }

        if (isMentor) {
          if ((mentorData?.id && mentorData?.bio) || (profile?.bio && profile.bio.length >= 10)) {
            setAppState('dashboard');
          } else {
            setAppState('mentor_onboarding');
          }
          return;
        }

        // Learner workflow: check onboarding status
        const status = await getOnboardingStatus(session.user.id);
        if (isRecoveryRef.current || checkIsRecoveryUrl()) {
          setAppState('recovery');
          return;
        }

        if (status.onboarding_complete) {
          setCareer(status.career);
          setSkills(status.skills);
          setAppState('dashboard');
        } else {
          setAppState('onboarding');
        }
      } catch (err) {
        if (isRecoveryRef.current || checkIsRecoveryUrl()) {
          setAppState('recovery');
          return;
        }
        console.error('Failed to resolve user routing:', err);
        bootstrappedUserIdRef.current = null;
        setBootError(err?.message || 'Unable to connect to Career Beacon services.');
        setAppState('boot_error');
      }
    };

    // Subscribe to Supabase auth events
    const { data: { subscription } } = supabase.auth.onAuthStateChange((event, session) => {
      if (event === 'PASSWORD_RECOVERY') {
        isRecoveryRef.current = true;
        setIsRecovery(true);
        setAppState('recovery');
        return;
      }

      if (isRecoveryRef.current || checkIsRecoveryUrl()) {
        setAppState('recovery');
        return;
      }

      bootstrap(session);
    });

    // Hydrate current session
    supabase.auth.getSession().then(({ data: { session } }) => {
      if (isRecoveryRef.current || checkIsRecoveryUrl()) {
        setAppState('recovery');
        return;
      }
      bootstrap(session);
    });

    return () => subscription.unsubscribe();
  }, []);

  const handleSelectRole = (selectedRole) => {
    setAuthConfig({ mode: 'signup', role: selectedRole });
    setAppState('auth');
  };

  const handleSignInClick = () => {
    setAuthConfig({ mode: 'signin', role: 'learner' });
    setAppState('auth');
  };

  const handleBackToLanding = () => {
    isRecoveryRef.current = false;
    setIsRecovery(false);
    setAppState('landing');
  };

  const handleOnboardingComplete = ({ career: c, skills: s }) => {
    setCareer(c);
    setSkills(s);
    setAppState('dashboard');
  };

  const handleSkillUpdated = ({ skillId, skillName, skillCategory, newProficiency, evidenceSource }) => {
    setSkills((prev) => {
      const exists = prev.some((s) => s.id === skillId);
      if (exists) {
        return prev.map((s) =>
          s.id === skillId
            ? {
                ...s,
                proficiency: newProficiency,
                ...(evidenceSource ? { evidence_source: evidenceSource } : {}),
              }
            : s
        );
      }
      // If a quiz verified a newly unlocked/domain skill not yet in local state, append it so the UI mirrors user_skills
      if (skillId && skillName) {
        return [
          ...prev,
          {
            id: skillId,
            name: skillName,
            category: skillCategory || 'Technical',
            proficiency: newProficiency,
            evidence_source: evidenceSource || 'quiz_verified',
            importance: 'optional',
          },
        ];
      }
      return prev;
    });
  };

  const handleRecoveryComplete = () => {
    isRecoveryRef.current = false;
    setIsRecovery(false);
    bootstrappedUserIdRef.current = null;
    setUser(null);
    setAuthConfig({ mode: 'signin', role: 'learner' });
    setAppState('auth');
  };

  const renderContent = () => {
    // 1. Loading View
    if (appState === 'loading') {
      return (
        <div
          style={{
            minHeight: '100svh',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            flexDirection: 'column',
            gap: '14px',
            background: 'var(--background)',
          }}
        >
          <div className="logo-mark__icon" style={{ width: '40px', height: '40px' }}>
            <Compass size={20} />
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px', color: 'var(--text-secondary)', fontSize: '0.9rem', fontWeight: 500 }}>
            <div className="spinner" />
            <span>Loading Career Beacon workspace...</span>
          </div>
        </div>
      );
    }

    // 1b. Boot Error View (never dump an already-onboarded user into onboarding on transient network failure)
    if (appState === 'boot_error') {
      return (
        <div
          style={{
            minHeight: '100svh',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            flexDirection: 'column',
            gap: '14px',
            padding: '24px',
            background: 'var(--background)',
            textAlign: 'center',
          }}
        >
          <AlertTriangle size={32} style={{ color: 'var(--warning, #d97706)' }} />
          <h2 style={{ fontSize: '1.15rem' }}>Unable to load your workspace</h2>
          <p style={{ fontSize: '0.88rem', color: 'var(--text-secondary)', maxWidth: '420px' }}>
            {bootError || 'The backend service may still be waking up. Please retry in a moment.'}
          </p>
          <div style={{ display: 'flex', gap: '10px' }}>
            <button type="button" className="btn btn--primary btn--sm" onClick={() => window.location.reload()}>
              Retry Connection
            </button>
            <button
              type="button"
              className="btn btn--ghost btn--sm"
              onClick={async () => {
                await supabase.auth.signOut();
                setAppState('landing');
              }}
            >
              Sign Out
            </button>
          </div>
        </div>
      );
    }

    // 2. Password Recovery View (highest priority)
    if (appState === 'recovery' || isRecovery) {
      return (
        <Login
          initialMode="recovery"
          onRecoveryComplete={handleRecoveryComplete}
          onBackToLanding={handleBackToLanding}
        />
      );
    }

    // 3. Unauthenticated Landing View
    if (appState === 'landing') {
      return (
        <Landing
          onSelectRole={handleSelectRole}
          onSignIn={handleSignInClick}
        />
      );
    }

    // 4. Auth View (Sign In or Sign Up with role metadata)
    if (appState === 'auth') {
      return (
        <Login
          initialMode={authConfig.mode}
          targetRole={authConfig.role}
          onBackToLanding={handleBackToLanding}
          onRecoveryComplete={handleRecoveryComplete}
        />
      );
    }

    // 5a. Mentor Onboarding
    if (appState === 'mentor_onboarding') {
      return (
        <MentorOnboarding
          user={user}
          userProfile={userProfile}
          onComplete={async () => {
            setUserProfile((prev) => ({ ...(prev || {}), role: 'mentor' }));
            if (user?.id) {
              const { data: refreshedProfile } = await supabase
                .from('profiles')
                .select('*')
                .eq('id', user.id)
                .maybeSingle();
              if (refreshedProfile) {
                setUserProfile({ ...refreshedProfile, role: 'mentor' });
              }
            }
            setAppState('dashboard');
          }}
        />
      );
    }

    // 5b. Learner Onboarding
    if (appState === 'onboarding') {
      return <LearnerOnboarding user={user} onComplete={handleOnboardingComplete} />;
    }

    // 5c. Admin Command Center
    if (appState === 'admin_portal') {
      return (
        <AdminPortal
          user={user}
          onSignOut={async () => {
            bootstrappedUserIdRef.current = null;
            try {
              await supabase.auth.signOut();
            } catch {}
            setAppState('landing');
            setUser(null);
            setUserProfile(null);
          }}
        />
      );
    }

    // 6. Main Dashboard View (Mentor Workspace vs Learner Dashboard)
    const userEmailStr = (user?.email || '').toLowerCase();
    const effectiveRole =
      userProfile?.role === 'mentor' ||
      user?.user_metadata?.role === 'mentor' ||
      userEmailStr.startsWith('mentor') ||
      (userProfile?.full_name || '').toLowerCase().includes('mentor')
        ? 'mentor'
        : (userProfile?.role || user?.user_metadata?.role || 'learner');
    if (effectiveRole === 'mentor') {
      return (
        <MentorDashboard
          key={user?.id || 'mentor'}
          user={user}
          userProfile={userProfile}
          onRecalibrateCareer={() => setAppState('mentor_onboarding')}
        />
      );
    }

    return (
      <LearnerDashboard
        key={user?.id || 'learner'}
        user={user}
        userProfile={userProfile}
        career={career}
        skills={skills}
        onSkillUpdated={handleSkillUpdated}
        onRecalibrateCareer={() => setAppState('onboarding')}
      />
    );
  };

  return (
    <>
      {isOffline && (
        <div
          role="alert"
          style={{
            background: 'var(--status-danger-bg)',
            color: 'var(--status-danger)',
            borderBottom: '1px solid var(--status-danger-bd)',
            padding: '10px 16px',
            fontSize: '0.84rem',
            fontWeight: 600,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            gap: '12px',
            position: 'sticky',
            top: 0,
            zIndex: 10000,
            boxShadow: 'var(--shadow-sm)',
            flexWrap: 'wrap',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <AlertTriangle size={16} />
            <span>Connection dropped. Actions requiring server response will resume once reconnected.</span>
          </div>
          <button
            type="button"
            className="btn btn--ghost btn--xs"
            onClick={handleManualNetworkCheck}
            disabled={checkingNetwork}
            style={{
              padding: '2px 8px',
              fontSize: '0.75rem',
              color: 'var(--status-danger)',
              border: '1px solid var(--status-danger-bd)',
              borderRadius: 'var(--r-sm)',
            }}
          >
            <RefreshCw size={12} className={checkingNetwork ? 'spinning' : ''} />
            <span>{checkingNetwork ? 'Checking...' : 'Retry Connection'}</span>
          </button>
        </div>
      )}

      {showOnlineToast && !isOffline && (
        <div
          role="status"
          className="animate-fade-in"
          style={{
            background: 'var(--status-success-bg)',
            color: 'var(--status-success)',
            borderBottom: '1px solid var(--status-success-bd)',
            padding: '8px 16px',
            fontSize: '0.84rem',
            fontWeight: 600,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            gap: '8px',
            position: 'sticky',
            top: 0,
            zIndex: 10000,
          }}
        >
          <CheckCircle2 size={16} />
          <span>Internet connection restored. You are back online!</span>
        </div>
      )}
      {renderContent()}
    </>
  );
}
